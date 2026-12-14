"""Local file storage for evidence, policy documents and reports.

Files are stored outside any web root under random names and are only served through authorised API
endpoints. Replace `LocalStorage` with an object-storage implementation for production.
"""

import hashlib
import uuid
from pathlib import Path

from app.config import get_settings


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def _path(self, area: str, name: str) -> Path:
        if "/" in name or "\\" in name or name.startswith("."):
            raise ValueError("Invalid stored filename")
        return self.root / area / name

    def save(self, area: str, data: bytes, suffix: str = "") -> tuple[str, str]:
        name = f"{uuid.uuid4().hex}{suffix}"
        path = self._path(area, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o600)
        return name, hashlib.sha256(data).hexdigest()

    def read(self, area: str, name: str) -> bytes:
        return self._path(area, name).read_bytes()

    def path(self, area: str, name: str) -> Path:
        return self._path(area, name)

    def delete(self, area: str, name: str) -> None:
        self._path(area, name).unlink(missing_ok=True)


def get_storage() -> LocalStorage:
    return LocalStorage(Path(get_settings().storage_dir))
