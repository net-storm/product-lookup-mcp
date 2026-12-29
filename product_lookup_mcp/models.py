from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Product:
    """What we know about a product. Names and package sizes only, never prices."""

    name: str
    brand: str | None = None
    size_text: str | None = None
    size_value: float | None = None
    size_unit: str | None = None  # g, kg, ml, l, pcs
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Product":
        fields = {"name", "brand", "size_text", "size_value", "size_unit", "note"}
        return cls(**{k: v for k, v in data.items() if k in fields})
