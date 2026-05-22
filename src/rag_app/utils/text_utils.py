import re


_WHITESPACE_RE = re.compile(r"\s+")


def normalize_whitespace(text: str) -> str:
    """规范化空白字符，减少解析和检索噪声。

    原因：空白不一致会影响 chunk 稳定性和检索质量，所以要尽早统一。
    """
    return _WHITESPACE_RE.sub(" ", text).strip()


def estimate_token_count(text: str) -> int:
    """在不引入分词器的情况下估算 token 数。

    原因：初版先用低成本近似值控制上下文长度，后面再接具体模型分词器。
    """
    # 初版近似：词元数量约等于词数乘以 1.3
    words = max(len(text.split()), 1)
    return int(words * 1.3)
