from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Bump when the provider request changes: older "not found" answers are then asked again.
QUERY_VERSION = 2


class JsonStore:
    """A small JSON file {key: value}. Writes are atomic so a crash cannot corrupt the file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


class OverrideStore(JsonStore):
    """Hand-made corrections. They always win over every other source."""

    def get(self, barcode: str) -> dict[str, Any] | None:
        return self.load().get(barcode)

    def set(self, barcode: str, entry: dict[str, Any]) -> dict[str, Any]:
        data = self.load()
        data[barcode] = {**entry, "updated_at": _now()}
        self.save(data)
        return data[barcode]

    def delete(self, barcode: str) -> bool:
        data = self.load()
        if barcode not in data:
            return False
        del data[barcode]
        self.save(data)
        return True


class CacheStore(JsonStore):
    """Results of earlier provider lookups: {barcode: {"product": {...} | None, "source", "fetched_at"}}."""

    def put(self, barcode: str, product: dict[str, Any] | None, source: str, fetched_at: str | None = None) -> None:
        data = self.load()
        data[barcode] = {"product": product, "source": source, "fetched_at": fetched_at or _now(), "query_version": QUERY_VERSION}
        self.save(data)
