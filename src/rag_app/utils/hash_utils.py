import hashlib


def sha256_text(text: str) -> str:
    """返回稳定的内容哈希，用于去重和增量索引。

    原因：RAG 索引需要确定性的指纹，才能识别内容变化并避免重复入库。
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
