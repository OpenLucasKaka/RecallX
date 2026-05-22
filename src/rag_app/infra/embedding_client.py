from __future__ import annotations

import json
import subprocess
import time

import httpx
import requests

from rag_app.core.config import settings
from rag_app.infra.vector_store import dummy_text_embedding


class EmbeddingClient:
    """从占位模式或外部接口提供 embedding 向量。

    原因：通过适配层隔离服务提供方，切换服务时不用改流程。
    """

    def embed(self, text: str) -> list[float]:
        """返回输入文本对应的 embedding 向量。

        原因：索引和检索都依赖一致的向量化行为。
        """
        if settings.embedding_provider == "dummy":
            return dummy_text_embedding(text)

        payload = {
            "model": settings.embedding_model,
            "input": text,
        }
        headers = {"Authorization": f"Bearer {settings.embedding_api_key}"}

        if settings.api_http_client == "curl":
            return self._embed_by_curl(payload)

        if settings.api_http_client == "requests":
            response = requests.post(
                settings.embedding_api_url,
                headers=headers,
                json=payload,
                timeout=30,
                verify=settings.embedding_tls_verify,
            )
            response.raise_for_status()
            body = response.json()
            return body["data"][0]["embedding"]

        with httpx.Client(timeout=30.0, verify=settings.embedding_tls_verify, trust_env=False) as client:
            response = client.post(settings.embedding_api_url, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()

        return body["data"][0]["embedding"]

    def _embed_by_curl(self, payload: dict[str, str]) -> list[float]:
        """通过 curl 子进程调用 embedding API，兼容特殊网关环境。

        原因：有些网关在旧版 Python TLS 栈下不稳定，但用 curl 更稳定，
        所以这里提供运行时兜底方案。
        """
        cmd = [
            "curl",
            "--http1.1",
            "-sS",
            "-m",
            "30",
            settings.embedding_api_url,
            "-H",
            f"Authorization: Bearer {settings.embedding_api_key}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload, ensure_ascii=False),
        ]
        if not settings.embedding_tls_verify:
            cmd.insert(1, "-k")

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                output = subprocess.check_output(cmd, text=True)
                body = json.loads(output)
                return body["data"][0]["embedding"]
            except Exception as exc:  # pragma: no cover - 依赖网络环境
                last_error = exc
                if attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise

        raise RuntimeError(f"Unexpected curl embedding failure: {last_error}")
