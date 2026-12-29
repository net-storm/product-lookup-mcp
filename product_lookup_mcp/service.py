from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from product_lookup_mcp.models import Product
from product_lookup_mcp.providers import Provider, ProviderError
from product_lookup_mcp.sizes import parse_size
from product_lookup_mcp.store import QUERY_VERSION, CacheStore, OverrideStore

_BARCODE_RE = re.compile(r"^\d{8,14}$")


class LookupService:
    """override file > cache > providers. Network is touched only for unknown barcodes."""

    def __init__(
        self,
        *,
        overrides: OverrideStore,
        cache: CacheStore,
        providers: list[Provider],
        delay_seconds: float = 1.5,
        not_found_ttl_days: int = 7,
        max_barcodes: int = 30,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.overrides = overrides
        self.cache = cache
        self.providers = providers
        self.delay_seconds = delay_seconds
        self.not_found_ttl = timedelta(days=not_found_ttl_days)
        self.max_barcodes = max_barcodes
        self._sleep = sleep
        self._now = now

    # ------------------------------------------------------------------

    def lookup(self, barcodes: list[str], *, refresh: bool = False) -> list[dict[str, Any]]:
        cleaned: list[str] = []
        for barcode in barcodes:
            text = str(barcode).strip()
            if text not in cleaned:
                cleaned.append(text)
        if not cleaned:
            raise ValueError("barcodes must not be empty")
        if len(cleaned) > self.max_barcodes:
            raise ValueError(f"too many barcodes ({len(cleaned)}), the limit is {self.max_barcodes} per call")

        overrides = self.overrides.load()
        cache = self.cache.load()
        results: list[dict[str, Any]] = []
        network_calls = 0

        for barcode in cleaned:
            if not _BARCODE_RE.match(barcode):
                results.append(self._result(barcode, "invalid_barcode", note="not a barcode (8-14 digits), nothing was looked up"))
                continue

            if barcode in overrides:
                results.append(self._result(barcode, "found", "override", Product.from_dict(overrides[barcode]), overrides[barcode].get("updated_at")))
                continue

            cached = cache.get(barcode)
            if cached and not refresh and self._cache_is_usable(cached):
                product = Product.from_dict(cached["product"]) if cached.get("product") else None
                results.append(
                    self._result(barcode, "found" if product else "not_found", "cache", product, cached.get("fetched_at"),
                                 note=None if product else "not found earlier; use refresh=true to ask again")
                )
                continue

            if not self.providers:
                results.append(self._result(barcode, "disabled", note="no online provider is enabled; only overrides and the cache are used"))
                continue

            if network_calls:
                self._sleep(self.delay_seconds)
            network_calls += 1
            results.append(self._ask_providers(barcode))
        return results

    def _ask_providers(self, barcode: str) -> dict[str, Any]:
        error: str | None = None
        for provider in self.providers:
            try:
                product = provider.lookup(barcode)
            except ProviderError as exc:
                error = f"{provider.name}: {exc}"
                continue
            if product is not None:
                self.cache.put(barcode, product.to_dict(), provider.name, self._now().isoformat())
                return self._result(barcode, "found", provider.name, product, self._now().isoformat())
            self.cache.put(barcode, None, provider.name, self._now().isoformat())
            return self._result(barcode, "not_found", provider.name, note="the source does not know this barcode")
        return self._result(barcode, "error", note=error or "no provider answered")

    def _cache_is_usable(self, cached: dict[str, Any]) -> bool:
        if cached.get("product"):
            return True
        if cached.get("query_version") != QUERY_VERSION:
            return False
        try:
            fetched = datetime.fromisoformat(cached["fetched_at"])
        except (KeyError, ValueError):
            return False
        return self._now() - fetched < self.not_found_ttl

    @staticmethod
    def _result(
        barcode: str, status: str, source: str | None = None, product: Product | None = None,
        fetched_at: str | None = None, note: str | None = None,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {"barcode": barcode, "status": status, "found": status == "found", "source": source}
        if product is not None:
            result.update(product.to_dict())
            result["fetched_at"] = fetched_at
        elif note:
            result["note"] = note
        if product is not None and note:
            result["note"] = note
        return result

    # ------------------------------------------------------------------ overrides

    def set_override(
        self, barcode: str, name: str, *, brand: str | None = None, size_text: str | None = None, note: str | None = None
    ) -> dict[str, Any]:
        barcode = str(barcode).strip()
        if not _BARCODE_RE.match(barcode):
            raise ValueError(f"not a barcode (8-14 digits): {barcode!r}")
        if not str(name).strip():
            raise ValueError("name must not be empty")
        size_value = size_unit = None
        if size_text:
            parsed = parse_size(size_text)
            if parsed:
                size_value, size_unit = parsed
        entry = Product(
            name=str(name).strip(), brand=brand or None, size_text=(size_text or "").strip() or None,
            size_value=size_value, size_unit=size_unit, note=note or None,
        ).to_dict()
        return {"barcode": barcode, **self.overrides.set(barcode, entry)}

    def delete_override(self, barcode: str) -> dict[str, Any]:
        barcode = str(barcode).strip()
        return {"barcode": barcode, "deleted": self.overrides.delete(barcode)}

    def list_overrides(self) -> list[dict[str, Any]]:
        return [{"barcode": code, **entry} for code, entry in sorted(self.overrides.load().items())]
