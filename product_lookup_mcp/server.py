from __future__ import annotations

import sys
from functools import lru_cache
from typing import Any

from mcp.server.fastmcp import FastMCP

from product_lookup_mcp.config import get_settings
from product_lookup_mcp.providers import Provider
from product_lookup_mcp.service import LookupService
from product_lookup_mcp.store import CacheStore, OverrideStore

mcp = FastMCP("product-lookup")

READ_ONLY_TOOL_NAMES = {
    "product_lookup_barcodes",
    "product_list_overrides",
}


@lru_cache
def get_service() -> LookupService:
    settings = get_settings()
    providers: list[Provider] = []
    if settings.chp_enabled:
        from product_lookup_mcp.providers.chp import ChpProvider, make_fetch

        providers.append(ChpProvider(fetch=make_fetch(timeout=settings.timeout_seconds)))
    return LookupService(
        overrides=OverrideStore(settings.data_dir / "overrides.json"),
        cache=CacheStore(settings.data_dir / "cache.json"),
        providers=providers,
        delay_seconds=settings.chp_delay_seconds,
        not_found_ttl_days=settings.not_found_ttl_days,
        max_barcodes=settings.max_barcodes_per_call,
    )


@mcp.tool()
def product_lookup_barcodes(barcodes: list[str], refresh: bool = False) -> Any:
    """Look up product names and package sizes by barcode. Names and sizes only, never prices.

    Order of sources: the hand-made corrections file (overrides) first, then the local cache, then
    the online provider (only if it is enabled). The answer is a HINT, not a fact: names and sizes
    from the web can be wrong (a 1.3 kg product was listed as 600 g), so check them against the
    receipt (Hebrew name, price per kg) before using them.

    Args:
        barcodes: Barcodes to look up (8-14 digits, at most 30 per call). Store internal codes
            such as "Внутренний код 1661" are not barcodes and are reported as invalid_barcode.
        refresh: Ask the online provider again even if the answer is cached.

    Returns:
        One entry per barcode: {"barcode", "status": found | not_found | invalid_barcode | disabled | error,
        "found", "source": override | cache | chp | null, "name", "brand", "size_text", "size_value",
        "size_unit" (g, kg, ml, l, pcs), "note", "fetched_at"}.
    """
    return get_service().lookup(barcodes, refresh=refresh)


@mcp.tool()
def product_list_overrides() -> Any:
    """List the hand-made corrections (barcode -> name, brand, size). They win over every other source."""
    return get_service().list_overrides()


def product_set_override(
    barcode: str,
    name: str,
    brand: str | None = None,
    size_text: str | None = None,
    note: str | None = None,
) -> Any:
    """Save a hand-made correction for a barcode. It overrides the cache and the online provider.

    Args:
        barcode: Barcode, 8-14 digits.
        name: Product name.
        brand: Brand or manufacturer.
        size_text: Package size as text, e.g. "1.3 ק\\"ג" or "600 г".
        note: Free-text note (why it differs from the source).
    """
    return get_service().set_override(barcode, name, brand=brand, size_text=size_text, note=note)


def product_delete_override(barcode: str) -> Any:
    """Delete the hand-made correction of a barcode (the cache and the online provider apply again)."""
    return get_service().delete_override(barcode)


WRITE_TOOL_FUNCTIONS = [product_set_override, product_delete_override]


def _register_write_tools() -> None:
    for fn in WRITE_TOOL_FUNCTIONS:
        mcp.tool()(fn)


def main() -> None:
    settings = get_settings()
    if settings.allow_writes:
        _register_write_tools()
    # Never print to stdout: stdio MCP uses it for JSON-RPC messages.
    print("product-lookup-mcp started", file=sys.stderr)
    if settings.transport == "http":
        from product_lookup_mcp.http import run_http

        run_http(mcp, settings)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
