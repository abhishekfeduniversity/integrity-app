"""File-type validation (by content, not by extension) and text extraction."""

import io
import re
import zipfile
from dataclasses import dataclass, field

import docx
import pymupdf
from PIL import Image

ALLOWED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
}

MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
}

IMAGE_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "GIF": "image/gif", "WEBP": "image/webp"}


class FileValidationError(ValueError):
    pass


@dataclass
class ValidatedFile:
    file_type: str
    mime_type: str
    extension: str


@dataclass
class Extraction:
    text: str
    method: str
    page_count: int | None = None
    metadata: dict = field(default_factory=dict)
    pages: list[str] = field(default_factory=list)


def validate_upload(filename: str, data: bytes, max_bytes: int) -> ValidatedFile:
    if not data:
        raise FileValidationError("The file is empty.")
    if len(data) > max_bytes:
        raise FileValidationError(f"The file exceeds the maximum size of {max_bytes // (1024 * 1024)} MB.")
    ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    file_type = ALLOWED_EXTENSIONS.get(ext)
    if not file_type:
        raise FileValidationError("Unsupported file type. Allowed: PDF, DOCX, TXT, PNG, JPG, GIF, WEBP.")

    if file_type == "pdf":
        if not data.startswith(b"%PDF-"):
            raise FileValidationError("File content is not a valid PDF.")
        try:
            pymupdf.open(stream=data, filetype="pdf").close()
        except Exception as exc:  # noqa: BLE001
            raise FileValidationError("The PDF could not be opened.") from exc
        return ValidatedFile("pdf", MIME_TYPES["pdf"], ext)

    if file_type == "docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = set(zf.namelist())
                if "word/document.xml" not in names:
                    raise FileValidationError("File content is not a valid DOCX document.")
                if any(n.lower().endswith("vbaproject.bin") for n in names):
                    raise FileValidationError("Macro-enabled documents are not accepted.")
                if sum(i.file_size for i in zf.infolist()) > max_bytes * 10:
                    raise FileValidationError("The DOCX archive expands beyond the permitted size.")
        except zipfile.BadZipFile as exc:
            raise FileValidationError("File content is not a valid DOCX document.") from exc
        return ValidatedFile("docx", MIME_TYPES["docx"], ext)

    if file_type == "txt":
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FileValidationError("Text files must be UTF-8 encoded.") from exc
        if b"\x00" in data:
            raise FileValidationError("Text file contains binary content.")
        return ValidatedFile("txt", MIME_TYPES["txt"], ext)

    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except Exception as exc:  # noqa: BLE001
        raise FileValidationError("File content is not a valid image.") from exc
    if fmt not in IMAGE_MIME:
        raise FileValidationError("Unsupported image format.")
    return ValidatedFile("image", IMAGE_MIME[fmt], ext)


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\u00ad", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _pdf_date(value: str | None) -> str | None:
    if not value:
        return None
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?", value)
    if not m:
        return value
    y, mo, d, h, mi = m.groups()
    return f"{y}-{mo}-{d}" + (f"T{h}:{mi or '00'}" if h else "")


def extract_text(file_type: str, data: bytes) -> Extraction:
    if file_type == "pdf":
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = [_clean(page.get_text("text")) for page in doc]
            meta = doc.metadata or {}
            metadata = {
                "author": meta.get("author") or None,
                "creator_tool": meta.get("creator") or None,
                "producer": meta.get("producer") or None,
                "title": meta.get("title") or None,
                "created": _pdf_date(meta.get("creationDate")),
                "modified": _pdf_date(meta.get("modDate")),
            }
            return Extraction("\n\n".join(p for p in pages if p), "pymupdf", len(pages),
                              {k: v for k, v in metadata.items() if v}, pages)

    if file_type == "docx":
        document = docx.Document(io.BytesIO(data))
        parts: list[str] = []
        for para in document.paragraphs:
            if para.text.strip():
                style = (para.style.name or "").lower() if para.style is not None else ""
                parts.append(("## " if style.startswith("heading") else "") + para.text.strip())
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        props = document.core_properties
        metadata = {
            "author": props.author or None,
            "last_modified_by": props.last_modified_by or None,
            "created": props.created.isoformat() if props.created else None,
            "modified": props.modified.isoformat() if props.modified else None,
            "revision": props.revision or None,
            "title": props.title or None,
        }
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "docProps/app.xml" in zf.namelist():
                    app_xml = zf.read("docProps/app.xml").decode("utf-8", "ignore")
                    for tag, key in (("TotalTime", "total_editing_minutes"), ("Application", "application")):
                        m = re.search(rf"<{tag}>([^<]*)</{tag}>", app_xml)
                        if m and m.group(1):
                            metadata[key] = int(m.group(1)) if m.group(1).isdigit() else m.group(1)
        except zipfile.BadZipFile:
            pass
        return Extraction(_clean("\n".join(parts)), "python-docx", None, {k: v for k, v in metadata.items() if v})

    if file_type == "txt":
        return Extraction(_clean(data.decode("utf-8")), "utf-8")

    if file_type == "image":
        with Image.open(io.BytesIO(data)) as img:
            meta = {"width": img.width, "height": img.height, "format": img.format}
        # OCR is not bundled; images are retained as visual evidence for human review.
        return Extraction("", "image-no-ocr", None, meta)

    raise ValueError(f"Unsupported file type {file_type}")


def word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text))
