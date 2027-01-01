"""本机词项索引 v1。以字面重合度召回，不依赖字典、训练模型或网络。"""

from collections import Counter
from math import log, sqrt
import re
from unicodedata import normalize
from zlib import crc32

from ..config import LOCAL_TERMS_DIM
from .base import BaseEmbeddingAdapter, EmbeddingRequest, EmbeddingResponse

_TOKENS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff\U00020000-\U000323af]+|[^\W_]")


def term_vector(text: str) -> list[float]:
    """保留英文单词、数字、汉字和相邻汉字对。版本升级时须同步更新绑定和签名。"""
    clean = normalize("NFKC", text).casefold()
    counts: Counter[str] = Counter()
    for match in _TOKENS.finditer(clean):
        token = match.group()
        if len(token) == 1 or token.isascii():
            counts[token] += 1
        else:
            counts.update(token)
            counts.update(token[i : i + 2] for i in range(len(token) - 1))
    if not counts:
        # 纯公式符号仍可索引，空白文本不能造成零向量。
        counts[clean.strip() or " "] = 1
    vector = [0.0] * LOCAL_TERMS_DIM
    for token, count in counts.items():
        bucket = crc32(token.encode("utf-8")) % LOCAL_TERMS_DIM
        weight = 0.5 if len(token) == 1 and not token.isascii() else 1.0
        vector[bucket] += weight * (1.0 + log(count))
    norm = sqrt(sum(value * value for value in vector))
    return [value / norm for value in vector]


class LocalTermsAdapter(BaseEmbeddingAdapter):
    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if request.contents is not None or request.dimensions != LOCAL_TERMS_DIM:
            raise ValueError("本机关键词索引仅支持固定维度的文字。")
        return EmbeddingResponse(
            embeddings=[term_vector(text) for text in request.texts],
            model=request.model,
            dimensions=LOCAL_TERMS_DIM,
            usage={},
        )

    def get_model_info(self) -> dict:
        return {"model": self.model, "dimensions": LOCAL_TERMS_DIM, "multimodal": False}
