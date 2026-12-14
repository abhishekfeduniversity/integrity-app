"""Embedding providers.

`hashing` is a local, offline, deterministic lexical embedding (signed feature hashing of word unigrams
and bigrams). It needs no external service and keeps policy text on-premises, but it captures lexical
rather than deep semantic similarity, so retrieval combines it with PostgreSQL full-text ranking.
`openai` uses a hosted embedding model (configure OPENAI_API_KEY) projected to EMBEDDING_DIM dimensions.
"""

import hashlib
import math
import re
from typing import Protocol

import httpx

from app.config import get_settings

STOPWORDS = set(
    "a an the and or of to in on for with by at from as is are was were be been being this that these those it its "
    "into than then there their they them which who whom whose what when where why how all any each other such "
    "may must should can could would will shall not no nor do does did has have had if but so also".split()
)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def stem(token: str) -> str:
    for suffix in ("ational", "ations", "ation", "ments", "ment", "ness", "ities", "ity", "ings", "ing", "ies",
                   "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return token


def tokenize(text: str) -> list[str]:
    return [stem(t) for t in TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbeddings:
    name = "hashing"

    def __init__(self, dim: int):
        self.dim = dim

    def _features(self, text: str) -> dict[str, float]:
        tokens = tokenize(text)
        feats: dict[str, float] = {}
        for t in tokens:
            feats[t] = feats.get(t, 0.0) + 1.0
        for a, b in zip(tokens, tokens[1:]):
            key = f"{a}_{b}"
            feats[key] = feats.get(key, 0.0) + 0.5
        return feats

    def embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for feat, count in self._features(text).items():
            digest = hashlib.blake2b(feat.encode(), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_one(t) for t in texts]


class OpenAIEmbeddings:
    name = "openai"

    def __init__(self, api_key: str, model: str, dim: int, timeout: float):
        self.api_key, self.model, self.dim, self.timeout = api_key, model, dim, timeout

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            resp = httpx.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": texts[i:i + 64], "dimensions": self.dim},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            out.extend(item["embedding"] for item in resp.json()["data"])
        return out


def get_embedding_provider() -> EmbeddingProvider:
    s = get_settings()
    if s.embedding_provider == "openai":
        if not s.openai_api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=openai requires OPENAI_API_KEY.")
        return OpenAIEmbeddings(s.openai_api_key, s.openai_embedding_model, s.embedding_dim, s.http_timeout_seconds)
    return HashingEmbeddings(s.embedding_dim)
