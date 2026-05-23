from __future__ import annotations

import json
import re
import subprocess
import time

import httpx
import requests

from rag_app.core.config import settings


class LLMClient:
    """调用配置好的 LLM 接口生成最终回答。

    原因：把生成模型的接入细节从检索业务逻辑中隔离出来。
    """

    def generate(self, query: str, context: str) -> str:
        """基于检索上下文生成回答。

        原因：把提示词策略集中管理，便于约束 RAG 回答只基于证据。
        """
        if not settings.llm_api_url:
            return f"[mock-answer] query={query}; context_length={len(context)}"

        payload = self._build_payload(query=query, context=context, strict=True)
        headers = {"Authorization": f"Bearer {settings.llm_api_key}"}

        if settings.api_http_client == "curl":
            content = self._generate_by_curl(payload)
            cleaned = self._sanitize_output(content)
            if cleaned:
                return cleaned
            retry_payload = self._build_payload(query=query, context=context, strict=False)
            return self._sanitize_output(self._generate_by_curl(retry_payload))

        if settings.api_http_client == "requests":
            response = requests.post(
                settings.llm_api_url,
                headers=headers,
                json=payload,
                timeout=60,
                verify=settings.llm_tls_verify,
            )
            response.raise_for_status()
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            cleaned = self._sanitize_output(content)
            if cleaned:
                return cleaned
            retry_payload = self._build_payload(query=query, context=context, strict=False)
            retry_resp = requests.post(
                settings.llm_api_url,
                headers=headers,
                json=retry_payload,
                timeout=60,
                verify=settings.llm_tls_verify,
            )
            retry_resp.raise_for_status()
            retry_body = retry_resp.json()
            return self._sanitize_output(retry_body["choices"][0]["message"]["content"])

        with httpx.Client(timeout=60.0, verify=settings.llm_tls_verify, trust_env=False) as client:
            response = client.post(settings.llm_api_url, headers=headers, json=payload)
            response.raise_for_status()
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            cleaned = self._sanitize_output(content)
            if cleaned:
                return cleaned
            retry_payload = self._build_payload(query=query, context=context, strict=False)
            retry_resp = client.post(settings.llm_api_url, headers=headers, json=retry_payload)
            retry_resp.raise_for_status()
            retry_body = retry_resp.json()
            return self._sanitize_output(retry_body["choices"][0]["message"]["content"])

    def _generate_by_curl(self, payload: dict[str, object]) -> str:
        """通过 curl 子进程调用聊天补全接口作为兜底方案。

        原因：和 embedding 的兜底方式保持一致，避免 Python TLS 或协议栈
        在特定环境下不稳定。
        """
        cmd = [
            "curl",
            "--http1.1",
            "-sS",
            "-m",
            "60",
            settings.llm_api_url,
            "-H",
            f"Authorization: Bearer {settings.llm_api_key}",
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(payload, ensure_ascii=False),
        ]
        if not settings.llm_tls_verify:
            cmd.insert(1, "-k")

        last_error: Exception | None = None
        for attempt in range(3):
            try:
                output = subprocess.check_output(cmd, text=True)
                body = json.loads(output)
                return body["choices"][0]["message"]["content"]
            except Exception as exc:  # pragma: no cover - 依赖网络环境
                last_error = exc
                if attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise

        raise RuntimeError(f"Unexpected curl llm failure: {last_error}")

    def _build_payload(self, query: str, context: str, strict: bool) -> dict[str, object]:
        """构造带显式反推理泄露约束的请求体。

        原因：强约束可以降低模型泄露思维链内容的概率。
        """
        if strict:
            system_prompt = """[ROLE]
You are a retrieval-grounded QA assistant.

[TASK]
Answer the user's question using only the provided context snippets.

[RULES]
1) Do not reveal thinking process, reasoning steps, analysis, scratchpad, or <think> content.
2) Do not fabricate facts outside the provided context.
3) If evidence is insufficient or conflicting, ask one short clarification question about missing boundary (time range, source scope, or object scope).
4) Keep the answer concise and factual.

[OUTPUT]
Return final answer text only. No headings, no bullets, no JSON, no extra tags."""
            user_prompt = (
                f"Question: {query}\n\n"
                f"Context:\n{context}\n\n"
                "Return final answer only."
            )
        else:
            system_prompt = """[ROLE]
You are a retrieval-grounded QA assistant.

[TASK]
Provide one final answer from context.

[RULES]
1) Never output chain-of-thought or analysis.
2) Use only context facts.
3) If uncertain, ask one short clarification question about missing boundary (time range, source scope, or object scope).

[OUTPUT]
Plain final answer text only."""
            user_prompt = (
                f"Question: {query}\n\n"
                f"Context:\n{context}\n\n"
                "Final answer only, one short paragraph."
            )

        return {
            "model": settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.0,
            "top_p": 0.9,
        }

    def _sanitize_output(self, text: str) -> str:
        """剥离模型输出中的推理痕迹，只保留最终答案。

        原因：即使模型仍输出推理过程，也要在服务端做确定性兜底清洗。
        """
        if not text:
            return "我暂时没检索到足够证据。请补充信息边界：时间范围、数据来源或对象范围。"

        cleaned = text
        cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
        cleaned = re.sub(r"(?is)thinking process:.*?(?=(final answer:|answer:|基于|根据|$))", "", cleaned)
        cleaned = re.sub(r"(?im)^(analysis|reasoning|thoughts?)\\s*:\\s*.*$", "", cleaned)
        cleaned = re.sub(r"(?im)^\\s*\\d+\\.\\s+\\*\\*.*$", "", cleaned)
        cleaned = cleaned.replace("cw\n</think>", "").strip()

        # 如果模型附带显式标签，只保留标签后的最终答案部分。
        for marker in ["Final Answer:", "Answer:", "最终答案：", "最终答案:"]:
            if marker in cleaned:
                cleaned = cleaned.split(marker, 1)[1].strip()

        return cleaned or "我暂时没检索到足够证据。请补充信息边界：时间范围、数据来源或对象范围。"
