"""Hybrid policy retrieval: pgvector cosine similarity fused with PostgreSQL full-text ranking."""

import re
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import PolicyChunk, PolicyDocument
from app.services.embeddings import STOPWORDS, get_embedding_provider

RRF_K = 60


@dataclass
class RetrievedChunk:
    chunk: PolicyChunk
    score: float
    vector_similarity: float | None
    text_rank: float | None

    def citation(self, key: str) -> dict:
        doc = self.chunk.document
        return {
            "key": key,
            "chunk_id": self.chunk.id,
            "document_id": doc.id,
            "policy_title": doc.title,
            "policy_code": doc.policy_code,
            "version_label": doc.version_label,
            "is_current": doc.is_current,
            "section": self.chunk.section_title,
            "clause": self.chunk.clause_ref,
            "page": self.chunk.page_number,
            "source_url": doc.source_url,
            "verification_status": doc.verification_status,
            "excerpt": self.chunk.text,
            "relevance": round(self.score, 4),
        }


def _or_tsquery(query: str) -> str | None:
    words = [w for w in re.findall(r"[a-zA-Z]{3,}", query.lower()) if w not in STOPWORDS]
    if not words:
        return None
    return " | ".join(dict.fromkeys(words))


def retrieve(db: Session, query: str, k: int = 6, include_superseded: bool = False,
             min_relevance: float = 0.0) -> list[RetrievedChunk]:
    provider = get_embedding_provider()
    query_vec = provider.embed([query])[0]
    base = select(PolicyChunk).join(PolicyDocument).where(PolicyDocument.status == "ready")
    if not include_superseded:
        base = base.where(PolicyDocument.is_current.is_(True))

    distance = PolicyChunk.embedding.cosine_distance(query_vec)
    vec_rows = db.execute(base.add_columns(distance.label("d")).order_by(distance).limit(k * 4)).all()

    ts_rows = []
    tsq = _or_tsquery(query)
    if tsq:
        tsquery = func.to_tsquery("english", tsq)
        rank = func.ts_rank_cd(PolicyChunk.tsv, tsquery, 32)
        ts_rows = db.execute(
            base.add_columns(rank.label("r")).where(PolicyChunk.tsv.op("@@")(tsquery)).order_by(text("r DESC"))
            .limit(k * 4)
        ).all()

    fused: dict[int, RetrievedChunk] = {}
    for rank_pos, (chunk, d) in enumerate(vec_rows):
        rc = fused.setdefault(chunk.id, RetrievedChunk(chunk, 0.0, None, None))
        rc.vector_similarity = 1.0 - float(d)
        rc.score += 1.0 / (RRF_K + rank_pos + 1)
    for rank_pos, (chunk, r) in enumerate(ts_rows):
        rc = fused.setdefault(chunk.id, RetrievedChunk(chunk, 0.0, None, None))
        rc.text_rank = float(r)
        rc.score += 1.0 / (RRF_K + rank_pos + 1)

    # Normalise so the best possible score (rank 1 in both lists) is 1.0.
    best = 2.0 / (RRF_K + 1)
    results = sorted(fused.values(), key=lambda r: r.score, reverse=True)
    for r in results:
        r.score = r.score / best
    return [r for r in results if r.score >= min_relevance][:k]
