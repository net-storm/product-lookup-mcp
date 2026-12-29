"""chp.co.il provider.

Reads the product name, the manufacturer/brand and the package size from the site's autocomplete
endpoint. The per-store price table is never used or stored. The owner of the site allowed personal
use of the data (not the price table); keep the request rate low (the service paces requests and
caches results).
"""

from __future__ import annotations

import html
import random
import re
from collections.abc import Callable

import requests

from product_lookup_mcp.models import Product
from product_lookup_mcp.providers import ProviderError
from product_lookup_mcp.sizes import parse_size

URL = "https://chp.co.il/autocompletion/product_extended"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Referer": "https://chp.co.il/",
    "X-Requested-With": "XMLHttpRequest",
}

_TAG_RE = re.compile(r"<[^>]+>")
_BRAND_RE = re.compile(r"יצרן/מותג:\s*([^,)]+)")

# fetch(barcode) -> raw autocomplete items
Fetch = Callable[[str], list[dict]]


def _clean(value: object) -> str:
    text = html.unescape(_TAG_RE.sub("", str(value or "")))
    return re.sub(r"\s+", " ", text).strip(" ,")


def parse_item(item: dict, barcode: str) -> Product | None:
    """Build a Product from one autocomplete item; None if the item is not for this barcode."""
    parts = item.get("parts") or {}
    text = _clean(parts.get("name_and_contents") or item.get("label"))
    maker = _clean(parts.get("manufacturer_and_barcode"))
    if not text or barcode not in f"{text} {maker}":
        return None

    brand_match = _BRAND_RE.search(maker)
    brand = brand_match.group(1).strip() if brand_match else None

    name, size_text, size_value, size_unit = text, None, None, None
    if "," in text:
        head, tail = text.rsplit(",", 1)
        size = parse_size(tail)
        if size is not None:
            name, size_text = head.strip(" ,"), tail.strip()
            size_value, size_unit = size
    if not name:
        return None
    return Product(name=name, brand=brand or None, size_text=size_text, size_value=size_value, size_unit=size_unit)


def make_fetch(*, timeout: float) -> Fetch:
    """HTTP GET with requests. Returns [] when the site does not know the barcode."""
    session = requests.Session()
    session.headers.update(HEADERS)

    def fetch(barcode: str) -> list[dict]:
        # No shopping address on purpose: with a city the site finds fewer products.
        params = {"term": barcode, "from": 0, "u": random.random()}
        try:
            response = session.get(URL, params=params, timeout=timeout)
        except requests.RequestException as exc:
            raise ProviderError(f"request failed: {exc}") from exc
        if response.status_code == 404:
            return []
        if response.status_code != 200:
            raise ProviderError(f"unexpected status {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError("response is not JSON") from exc
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    return fetch


class ChpProvider:
    name = "chp"

    def __init__(self, *, fetch: Fetch) -> None:
        self._fetch = fetch

    def lookup(self, barcode: str) -> Product | None:
        for item in self._fetch(barcode):
            product = parse_item(item, barcode)
            if product is not None:
                return product
        return None