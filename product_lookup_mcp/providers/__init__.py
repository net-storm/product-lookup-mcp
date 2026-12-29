from __future__ import annotations

from typing import Protocol

from product_lookup_mcp.models import Product


class ProviderError(Exception):
    """The provider could not answer (network error, blocked, bad response). Nothing is cached."""


class Provider(Protocol):
    name: str

    def lookup(self, barcode: str) -> Product | None:
        """Return the product, None when the source does not know the barcode, or raise ProviderError."""
