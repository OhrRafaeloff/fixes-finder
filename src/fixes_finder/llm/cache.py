"""Disk cache for model responses: the same request twice costs one API call.

Key = sha256 of everything that affects the answer (model, system prompt, tools,
full history). Re-running an experiment, or resuming after a crash, is then free.
"""

import hashlib
from pathlib import Path


class DiskCache:
    def __init__(self, directory: Path) -> None:
        self.dir = directory

    @staticmethod
    def key(*parts: str) -> str:
        h = hashlib.sha256()
        for part in parts:
            h.update(part.encode("utf-8"))
            h.update(b"\x00")  # separator, so ("ab", "c") and ("a", "bc") differ
        return h.hexdigest()

    def _file(self, key: str) -> Path:
        return self.dir / key[:2] / f"{key}.json"  # 256 subfolders, not 10k files in one

    def get(self, key: str) -> str | None:
        file = self._file(key)
        return file.read_text("utf-8") if file.exists() else None

    def put(self, key: str, value: str) -> None:
        file = self._file(key)
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(".tmp")
        tmp.write_text(value, "utf-8")
        tmp.replace(file)  # atomic: a crash never leaves a half-written file
