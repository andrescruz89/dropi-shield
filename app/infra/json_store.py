"""Almacenamiento JSON atómico y thread-safe para data/."""

import json
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Any


class JsonStore:
    """Gestiona lectura/escritura atómica de un archivo JSON con lock por instancia."""

    def __init__(self, path: Path, default_factory):
        self.path = Path(path)
        self._default_factory = default_factory
        self._lock = RLock()

    def ensure_exists(self) -> None:
        with self._lock:
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.write(self._default_factory())

    def read(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                data = self._default_factory()
                self.write(data)
                return data
            with self.path.open("r", encoding="utf-8") as f:
                return json.load(f)

    def write(self, data: dict[str, Any]) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(
                dir=str(self.path.parent),
                prefix=f".{self.path.stem}_",
                suffix=".tmp",
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                os.replace(tmp_path, self.path)
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise
