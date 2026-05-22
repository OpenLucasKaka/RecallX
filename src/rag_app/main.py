from fastapi import FastAPI

from rag_app.api.deps import close_resources
from rag_app.api.routes import router
from rag_app.core.config import settings

app = FastAPI(title=settings.app_name)
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    """返回服务存活状态。

    原因：部署和本地调试都需要一个低成本的健康检查信号。
    """
    return {"status": "ok"}


@app.on_event("shutdown")
def on_shutdown() -> None:
    """在进程退出前关闭长生命周期资源。

    原因：优雅关闭可以减少后端客户端析构阶段的副作用。
    """
    close_resources()
