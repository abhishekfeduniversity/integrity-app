"""Policy knowledge-base ingestion and versioning."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PolicyChunk, PolicyDocument
from app.services.chunking import chunk_document
from app.services.embeddings import get_embedding_provider, tokenize
from app.services.extraction import extract_text
from app.services.storage import get_storage


def ingest_policy(db: Session, doc: PolicyDocument, file_type: str, data: bytes) -> PolicyDocument:
    """Extract, chunk and embed a stored policy document. Commits on completion."""
    try:
        extraction = extract_text(file_type, data)
        if not extraction.text.strip():
            raise ValueError("No text could be extracted from this document.")
        chunks = chunk_document(file_type, data if file_type == "pdf" else None, extraction.text, doc.title)
        if not chunks:
            raise ValueError("The document did not produce any policy sections.")
        provider = get_embedding_provider()
        vectors = provider.embed([f"{c.section_title or ''}\n{c.text}" for c in chunks])
        doc.chunks.clear()
        for i, (c, vec) in enumerate(zip(chunks, vectors)):
            doc.chunks.append(
                PolicyChunk(
                    chunk_index=i,
                    section_title=(c.section_title or "")[:300] or None,
                    clause_ref=(c.clause_ref or "")[:120] or None,
                    page_number=c.page_number,
                    text=c.text,
                    token_count=len(tokenize(c.text)),
                    embedding=vec,
                )
            )
        doc.chunk_count = len(chunks)
        doc.embedding_provider = provider.name
        doc.status = "ready"
        doc.error = None
    except Exception as exc:  # noqa: BLE001
        doc.status = "failed"
        doc.error = str(exc)[:500]
    db.commit()
    return doc


def supersede(db: Session, new_doc: PolicyDocument, old_doc: PolicyDocument) -> None:
    """Mark an older version as superseded. Its chunks are retained so earlier analyses keep their
    citations, but they are excluded from retrieval for new questions."""
    old_doc.is_current = False
    old_doc.superseded_at = datetime.now(timezone.utc)
    new_doc.supersedes_id = old_doc.id
    if not new_doc.policy_code:
        new_doc.policy_code = old_doc.policy_code


def reembed_all(db: Session) -> int:
    """Re-embed every chunk (after changing EMBEDDING_PROVIDER)."""
    provider = get_embedding_provider()
    chunks = db.scalars(select(PolicyChunk)).all()
    for i in range(0, len(chunks), 64):
        batch = chunks[i:i + 64]
        for c, vec in zip(batch, provider.embed([f"{c.section_title or ''}\n{c.text}" for c in batch])):
            c.embedding = vec
    for doc in db.scalars(select(PolicyDocument)).all():
        doc.embedding_provider = provider.name
    db.commit()
    return len(chunks)


def read_policy_file(doc: PolicyDocument) -> bytes | None:
    if not doc.stored_filename:
        return None
    return get_storage().read("policies", doc.stored_filename)
