from __future__ import annotations

import logging


def get_logger(name: str) -> logging.Logger:
    """返回项目统一 logger。

    原因：把日志输出收口到标准 logging，后续可以再接文件、JSON 或外部采集。
    """
    logger = logging.getLogger(name)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    return logger
