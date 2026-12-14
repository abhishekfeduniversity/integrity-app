"""Structure-aware chunking of policy documents.

Chunks never cross section boundaries and carry the section heading, a clause/activity reference
(where one can be identified) and the source page so that citations are traceable.
"""

import io
import re
from collections import Counter
from dataclasses import dataclass

import pymupdf

TARGET_CHARS = 1100
MAX_CHARS = 1600

# Table header cells in University procedure documents that should not be treated as headings.
NON_HEADINGS = {"activity", "responsibility", "steps", "term", "definition", "table of contents"}

PAGE_FOOTER_RE = re.compile(r"^page:?\s*\d+\s*(of\s*\d+)?$", re.I)
CLAUSE_MARK_RE = re.compile(r"^(\d{1,2}[A-Z]|[A-Z])\.?$")


@dataclass
class Block:
    kind: str  # heading | text | clause
    text: str
    page: int | None = None


@dataclass
class ChunkData:
    section_title: str | None
    clause_ref: str | None
    page_number: int | None
    text: str


def _repeated_lines(pages: list[list[str]]) -> set[str]:
    if len(pages) < 3:
        return set()
    counts = Counter(line for page in pages for line in set(page) if line)
    threshold = max(3, int(len(pages) * 0.4))
    return {line for line, n in counts.items() if n >= threshold}


def pdf_blocks(data: bytes) -> list[Block]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    page_lines: list[list[tuple[str, float, bool]]] = []
    sizes: Counter = Counter()
    for page in doc:
        lines = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                text = " ".join(s["text"].strip() for s in spans).strip()
                size = max(s["size"] for s in spans)
                bold = all((s["flags"] & 16) or "bold" in s["font"].lower() for s in spans)
                lines.append((text, round(size, 1), bold))
                sizes[round(size, 1)] += len(text)
        page_lines.append(lines)
    doc.close()

    body_size = sizes.most_common(1)[0][0] if sizes else 10.0
    repeated = _repeated_lines([[t for t, _, _ in lines] for lines in page_lines])
    blocks: list[Block] = []
    in_toc = False
    for page_no, lines in enumerate(page_lines, start=1):
        for text, size, bold in lines:
            if text in repeated or PAGE_FOOTER_RE.match(text):
                continue
            if text.lower() == "table of contents":
                in_toc = True
                continue
            if in_toc:
                if re.search(r"\.{4,}\s*\d+$", text):
                    continue
                in_toc = False
            if re.search(r"\.{6,}\s*\d+$", text):
                continue
            is_heading = (
                len(text) <= 90
                and text.lower() not in NON_HEADINGS
                and not text.endswith((".", ",", ";", ":"))
                and (size >= body_size + 1.5 or (bold and size >= body_size and len(text.split()) <= 12))
            )
            if CLAUSE_MARK_RE.match(text):
                blocks.append(Block("clause", text, page_no))
            elif is_heading and text[:1].isupper() or (is_heading and text[:1].isdigit()):
                blocks.append(Block("heading", text, page_no))
            else:
                blocks.append(Block("text", text, page_no))
    return _merge_heading_runs(blocks)


def _merge_heading_runs(blocks: list[Block]) -> list[Block]:
    """Headings that wrap over several lines arrive as consecutive heading blocks."""
    merged: list[Block] = []
    for b in blocks:
        if b.kind == "heading" and merged and merged[-1].kind == "heading" and b.text[:1].islower() \
                and len(merged[-1].text) + len(b.text) < 130:
            merged[-1] = Block("heading", f"{merged[-1].text} {b.text}", b.page)
        else:
            merged.append(b)
    return merged


def text_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            blocks.append(Block("text", ""))
            continue
        md = re.match(r"^#{1,6}\s+(.*)$", line)
        if md:
            blocks.append(Block("heading", md.group(1).strip()))
        elif (len(line) <= 80 and not line.endswith((".", ",", ";", ":", ")")) and len(line.split()) <= 10
              and (line.isupper() or re.match(r"^(\d+(\.\d+)*\.?|[A-Z]\.)\s+[A-Z]", line))):
            blocks.append(Block("heading", line.title() if line.isupper() else line))
        else:
            blocks.append(Block("text", line))
    return blocks


def _join_lines(lines: list[str]) -> str:
    out = ""
    for line in lines:
        if not out:
            out = line
        elif line.startswith(("•", "-", "–", "*")) or re.match(r"^(\d+|[a-z]|[ivx]+)[.)]\s", line):
            out += "\n" + line
        elif out.endswith("-") and not out.endswith(" -"):
            out = out[:-1] + line
        else:
            out += " " + line
    return re.sub(r"[ \t]+", " ", out).strip()


def chunk_blocks(blocks: list[Block], default_title: str | None = None) -> list[ChunkData]:
    chunks: list[ChunkData] = []
    section = default_title
    clause: str | None = None
    pending_clause_label = False
    buf: list[str] = []
    buf_page: int | None = None
    paragraphs: list[tuple[str, int | None]] = []

    def flush_paragraph():
        nonlocal buf, buf_page
        if buf:
            paragraphs.append((_join_lines(buf), buf_page))
        buf, buf_page = [], None

    def flush_chunks():
        flush_paragraph()
        current: list[str] = []
        page: int | None = None
        for para, para_page in paragraphs:
            if current and sum(len(p) for p in current) + len(para) > TARGET_CHARS:
                chunks.append(ChunkData(section, clause, page, "\n".join(current)))
                current = [current[-1]] if len(current[-1]) < 300 else []
                page = para_page
            if page is None:
                page = para_page
            while len(para) > MAX_CHARS:
                cut = para.rfind(". ", 0, MAX_CHARS)
                cut = cut + 1 if cut > MAX_CHARS // 2 else MAX_CHARS
                chunks.append(ChunkData(section, clause, page, "\n".join(current + [para[:cut].strip()])))
                current, para = [], para[cut:].strip()
            if para:
                current.append(para)
        if current and len(" ".join(current)) > 40:
            chunks.append(ChunkData(section, clause, page, "\n".join(current)))
        paragraphs.clear()

    for block in blocks:
        if block.kind == "heading":
            flush_chunks()
            section, clause = block.text, None
            continue
        if block.kind == "clause":
            flush_chunks()
            clause = block.text
            pending_clause_label = True
            continue
        if not block.text:
            flush_paragraph()
            continue
        if pending_clause_label:
            clause = f"{clause} – {block.text}" if len(block.text) <= 80 else clause
            pending_clause_label = False
            if len(block.text) <= 80:
                continue
        if buf_page is None:
            buf_page = block.page
        buf.append(block.text)
        # Lines ending a sentence near the end of a short line are a reasonable paragraph boundary.
        if block.text.endswith((".", ":")) and len(block.text) < 60:
            flush_paragraph()
    flush_chunks()
    return [c for c in chunks if c.text.strip()]


def chunk_document(file_type: str, data: bytes | None, text: str, title: str) -> list[ChunkData]:
    if file_type == "pdf" and data is not None:
        return chunk_blocks(pdf_blocks(data), default_title=title)
    return chunk_blocks(text_blocks(text), default_title=title)


def load_pdf(data: bytes) -> pymupdf.Document:
    return pymupdf.open(stream=io.BytesIO(data), filetype="pdf")
