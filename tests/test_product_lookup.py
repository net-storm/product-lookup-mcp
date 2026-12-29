from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import requests

from product_lookup_mcp import server
from product_lookup_mcp.config import Settings
from product_lookup_mcp.models import Product
from product_lookup_mcp.providers import ProviderError
from product_lookup_mcp.providers.chp import ChpProvider, make_fetch, parse_item
from product_lookup_mcp.service import LookupService
from product_lookup_mcp.sizes import parse_size
from product_lookup_mcp.store import CacheStore, OverrideStore

PELMENI = "7290006337993"
YOGURT = "5202082001479"


# --- sizes --------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("600 גרם", (600.0, "g")),
        ('1.3 ק"ג', (1.3, "kg")),
        ('1 ק"ג', (1.0, "kg")),
        ("800 מ\"ל", (800.0, "ml")),
        ("1,5 ליטר", (1.5, "l")),
        ("24 יח'", (24.0, "pcs")),
        ("500 г", (500.0, "g")),
        ("2 kg", (2.0, "kg")),
    ],
)
def test_parse_size(text: str, expected: tuple[float, str]) -> None:
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["פלמני", "", "600", "גרם", "ABC"])
def test_parse_size_rejects_non_sizes(text: str) -> None:
    assert parse_size(text) is None


# --- chp provider -----------------------------------------------------------------------------------

def _item(text: str, maker: str = "", **extra: Any) -> dict[str, Any]:
    return {"id": 1, "label": text, "parts": {"name_and_contents": text, "manufacturer_and_barcode": maker, **extra}}


def test_item_with_name_and_size() -> None:
    item = _item("פלמני כיסוני בשר רמי לוי, 600 גרם", f"ברקוד: {PELMENI}")

    assert parse_item(item, PELMENI) == Product(
        name="פלמני כיסוני בשר רמי לוי", size_text="600 גרם", size_value=600.0, size_unit="g"
    )


def test_item_with_manufacturer_and_barcode() -> None:
    item = _item('יוגורט יווני, 1 ק"ג', f"(יצרן/מותג: פאגה, ברקוד: {YOGURT})")

    product = parse_item(item, YOGURT)

    assert product is not None
    assert (product.name, product.brand, product.size_text, product.size_value, product.size_unit) == (
        "יוגורט יווני", "פאגה", '1 ק"ג', 1.0, "kg",
    )


def test_item_without_a_size_keeps_the_whole_name() -> None:
    item = _item("לחם אחיד פרוס דוידוביץ", f"ברקוד: {PELMENI}")

    assert parse_item(item, PELMENI) == Product(name="לחם אחיד פרוס דוידוביץ")


def test_item_with_a_comma_inside_the_name_is_not_cut() -> None:
    item = _item("חלב, תנובה 3%, 1 ליטר", f"ברקוד: {PELMENI}")

    product = parse_item(item, PELMENI)

    assert product is not None and product.name == "חלב, תנובה 3%" and product.size_unit == "l"


def test_html_tags_and_entities_are_cleaned() -> None:
    item = _item("<b>פלמני</b>   רמי&nbsp;לוי, 600 גרם", f"ברקוד: {PELMENI}")

    product = parse_item(item, PELMENI)

    assert product is not None and product.size_value == 600.0
    assert "<" not in product.name and "  " not in product.name


def test_label_is_used_when_name_and_contents_is_missing() -> None:
    item = {"id": 1, "label": "לחם אחיד", "parts": {"manufacturer_and_barcode": f"ברקוד: {PELMENI}"}}

    assert parse_item(item, PELMENI) == Product(name="לחם אחיד")


def test_item_of_another_barcode_gives_none() -> None:
    assert parse_item(_item("אחר, 1 ליטר", f"ברקוד: {YOGURT}"), PELMENI) is None


@pytest.mark.parametrize(
    "item", [{}, {"parts": None}, {"parts": {}}, {"label": ""}, _item(", ", f"ברקוד: {PELMENI}")],
)
def test_unusable_items_give_none(item: dict[str, Any]) -> None:
    assert parse_item(item, PELMENI) is None


def test_chp_provider_asks_for_the_barcode() -> None:
    calls: list[str] = []

    def fetch(barcode: str) -> list[dict]:
        calls.append(barcode)
        return [_item("פלמני, 600 גרם", f"ברקוד: {PELMENI}")]

    product = ChpProvider(fetch=fetch).lookup(PELMENI)

    assert product is not None and product.size_value == 600.0
    assert calls == [PELMENI]


def test_chp_provider_skips_items_of_other_barcodes() -> None:
    items = [_item("אחר, 1 ליטר", f"ברקוד: {YOGURT}"), _item("פלמני, 600 גרם", f"ברקוד: {PELMENI}")]

    product = ChpProvider(fetch=lambda barcode: items).lookup(PELMENI)

    assert product is not None and product.name == "פלמני"


def test_chp_provider_gives_none_when_nothing_matches() -> None:
    other = [_item("אחר", f"ברקוד: {YOGURT}")]

    assert ChpProvider(fetch=lambda barcode: []).lookup(PELMENI) is None
    assert ChpProvider(fetch=lambda barcode: other).lookup(PELMENI) is None


class _Response:
    def __init__(self, status: int = 200, payload: Any = None, *, bad_json: bool = False) -> None:
        self.status_code = status
        self._payload = payload
        self._bad_json = bad_json

    def json(self) -> Any:
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


def _patch_get(monkeypatch: pytest.MonkeyPatch, outcome: _Response | Exception) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []

    def fake_get(self: requests.Session, url: str, params: dict[str, Any] | None = None, timeout: float | None = None, **kwargs: Any) -> _Response:
        seen.append({"url": url, "params": params, "timeout": timeout})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(requests.Session, "get", fake_get)
    return seen


def test_fetch_sends_the_barcode_without_a_city(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _patch_get(monkeypatch, _Response(payload=[{"id": 1}, "junk"]))

    items = make_fetch(timeout=7.0)(PELMENI)

    assert items == [{"id": 1}]
    assert seen[0]["url"].startswith("https://chp.co.il/")
    assert seen[0]["params"]["term"] == PELMENI 
    assert not any(key.startswith("shopping_address") for key in seen[0]["params"])
    assert seen[0]["timeout"] == 7.0


def test_fetch_404_means_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_get(monkeypatch, _Response(status=404))

    assert make_fetch(timeout=5.0)(PELMENI) == []


@pytest.mark.parametrize("status", [403, 429, 500])
def test_fetch_other_statuses_are_provider_errors(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    _patch_get(monkeypatch, _Response(status=status))

    with pytest.raises(ProviderError, match="unexpected status"):
        make_fetch(timeout=5.0)(PELMENI)


def test_fetch_non_json_is_a_provider_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_get(monkeypatch, _Response(bad_json=True))

    with pytest.raises(ProviderError, match="not JSON"):
        make_fetch(timeout=5.0)(PELMENI)


def test_fetch_network_errors_are_provider_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_get(monkeypatch, requests.ConnectionError("boom"))

    with pytest.raises(ProviderError, match="request failed"):
        make_fetch(timeout=5.0)(PELMENI)


def test_fetch_json_that_is_not_a_list_gives_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_get(monkeypatch, _Response(payload={"error": "x"}))

    assert make_fetch(timeout=5.0)(PELMENI) == []


# --- service -----------------------------------------------------------------------------------

class FakeProvider:
    name = "fake"

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def lookup(self, barcode: str) -> Product | None:
        self.calls.append(barcode)
        answer = self.answers.get(barcode)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def clock() -> dict[str, datetime]:
    return {"now": datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)}


def _service(tmp_path: Path, provider: FakeProvider | None, clock: dict[str, datetime], sleeps: list[float] | None = None, **kwargs: Any) -> LookupService:
    return LookupService(
        overrides=OverrideStore(tmp_path / "overrides.json"),
        cache=CacheStore(tmp_path / "cache.json"),
        providers=[provider] if provider else [],
        sleep=(sleeps.append if sleeps is not None else (lambda s: None)),
        now=lambda: clock["now"],
        **kwargs,
    )


def test_provider_answer_is_returned_and_cached(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: Product(name="פלמני", size_text="600 גרם", size_value=600.0, size_unit="g")})
    service = _service(tmp_path, provider, clock)

    first = service.lookup([PELMENI])[0]
    second = service.lookup([PELMENI])[0]

    assert first["status"] == "found" and first["source"] == "fake" and first["size_unit"] == "g"
    assert second["source"] == "cache" and second["name"] == "פלמני"
    assert provider.calls == [PELMENI]          # the second call never reached the provider


def test_override_wins_over_cache_and_provider(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: Product(name="פלמני", size_text="600 גרם", size_value=600.0, size_unit="g")})
    service = _service(tmp_path, provider, clock)
    service.lookup([PELMENI])
    service.set_override(PELMENI, "Пельмени Элитния «Сибирские»", size_text="1.3 кг", note="chp says 600 g")

    result = service.lookup([PELMENI])[0]

    assert result["source"] == "override" and result["name"].startswith("Пельмени")
    assert result["size_value"] == 1.3 and result["size_unit"] == "kg" and result["note"] == "chp says 600 g"
    assert provider.calls == [PELMENI]


def test_deleting_an_override_brings_back_the_cache(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: Product(name="פלמני")})
    service = _service(tmp_path, provider, clock)
    service.lookup([PELMENI])
    service.set_override(PELMENI, "mine")

    assert service.delete_override(PELMENI) == {"barcode": PELMENI, "deleted": True}
    assert service.delete_override(PELMENI)["deleted"] is False
    assert service.lookup([PELMENI])[0]["source"] == "cache"


def test_not_found_is_cached_for_a_while_then_asked_again(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({})
    service = _service(tmp_path, provider, clock, not_found_ttl_days=7)

    assert service.lookup([YOGURT])[0]["status"] == "not_found"
    assert service.lookup([YOGURT])[0]["source"] == "cache"
    assert provider.calls == [YOGURT]

    clock["now"] += timedelta(days=8)
    service.lookup([YOGURT])

    assert provider.calls == [YOGURT, YOGURT]


def test_refresh_asks_the_provider_again(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: Product(name="פלמני")})
    service = _service(tmp_path, provider, clock)
    service.lookup([PELMENI])

    service.lookup([PELMENI], refresh=True)

    assert provider.calls == [PELMENI, PELMENI]


def test_provider_errors_are_reported_and_not_cached(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: ProviderError("blocked")})
    service = _service(tmp_path, provider, clock)

    result = service.lookup([PELMENI])[0]

    assert result["status"] == "error" and "blocked" in result["note"]
    assert CacheStore(tmp_path / "cache.json").load() == {}


def test_without_a_provider_only_overrides_and_cache_are_used(tmp_path: Path, clock: dict[str, datetime]) -> None:
    service = _service(tmp_path, None, clock)

    assert service.lookup([PELMENI])[0]["status"] == "disabled"
    service.set_override(PELMENI, "mine")
    assert service.lookup([PELMENI])[0]["source"] == "override"


@pytest.mark.parametrize("value", ["Внутренний код 1661", "1661", "abc", "", "12345678901234567"])
def test_non_barcodes_are_never_looked_up(tmp_path: Path, clock: dict[str, datetime], value: str) -> None:
    provider = FakeProvider({})
    service = _service(tmp_path, provider, clock)

    result = service.lookup([value or " ", PELMENI])[0]

    assert result["status"] == "invalid_barcode"
    assert provider.calls == [PELMENI]


def test_requests_are_paced_and_only_for_network_calls(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({"7290000000001": Product(name="a"), "7290000000002": Product(name="b"), "7290000000003": Product(name="c")})
    sleeps: list[float] = []
    service = _service(tmp_path, provider, clock, sleeps, delay_seconds=2.0)
    service.set_override("7290000000002", "mine")

    service.lookup(["7290000000001", "7290000000002", "7290000000003"])

    assert provider.calls == ["7290000000001", "7290000000003"]
    assert sleeps == [2.0]                       # one pause between the two network calls, none for the override


def test_duplicates_are_collapsed_and_the_limit_is_enforced(tmp_path: Path, clock: dict[str, datetime]) -> None:
    provider = FakeProvider({PELMENI: Product(name="a")})
    service = _service(tmp_path, provider, clock, max_barcodes=3)

    assert len(service.lookup([PELMENI, PELMENI, f" {PELMENI} "])) == 1
    with pytest.raises(ValueError, match="too many"):
        service.lookup([f"729000000000{i}" for i in range(4)])
    with pytest.raises(ValueError, match="empty"):
        service.lookup([])


def test_override_validation(tmp_path: Path, clock: dict[str, datetime]) -> None:
    service = _service(tmp_path, None, clock)

    with pytest.raises(ValueError):
        service.set_override("abc", "x")
    with pytest.raises(ValueError):
        service.set_override(PELMENI, "  ")
    assert service.list_overrides() == []


def test_stores_survive_a_corrupt_file(tmp_path: Path, clock: dict[str, datetime]) -> None:
    (tmp_path / "cache.json").write_text("{not json", encoding="utf-8")
    service = _service(tmp_path, FakeProvider({PELMENI: Product(name="a")}), clock)

    assert service.lookup([PELMENI])[0]["status"] == "found"
    assert not list(tmp_path.glob("*.tmp"))


# --- server ---------------------------------------------------------------------------------------

def test_read_only_tools_are_registered_and_write_tools_are_not() -> None:
    import asyncio

    names = {t.name for t in asyncio.run(server.mcp.list_tools())}

    assert names == server.READ_ONLY_TOOL_NAMES
    assert not {fn.__name__ for fn in server.WRITE_TOOL_FUNCTIONS} & names


@pytest.mark.parametrize("allow, expect_write", [(False, False), (True, True)])
def test_main_registers_write_tools_only_when_allowed(monkeypatch: pytest.MonkeyPatch, allow: bool, expect_write: bool) -> None:
    registered: list[str] = []
    monkeypatch.setattr(server, "get_settings", lambda: Settings(PRODUCT_LOOKUP_ALLOW_WRITES=allow))
    monkeypatch.setattr(server, "_register_write_tools", lambda: registered.append("write"))
    monkeypatch.setattr(server.mcp, "run", lambda **kw: None)

    server.main()

    assert (registered == ["write"]) is expect_write


def test_tools_call_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, Any]] = []

    class Fake:
        def lookup(self, barcodes: list[str], *, refresh: bool) -> list[str]:
            calls.append(("lookup", (barcodes, refresh)))
            return []

        def list_overrides(self) -> list[str]:
            calls.append(("list", None))
            return []

        def set_override(self, barcode: str, name: str, **kw: Any) -> dict[str, str]:
            calls.append(("set", (barcode, name, kw)))
            return {}

        def delete_override(self, barcode: str) -> dict[str, str]:
            calls.append(("delete", barcode))
            return {}

    monkeypatch.setattr(server, "get_service", lambda: Fake())

    server.product_lookup_barcodes([PELMENI], refresh=True)
    server.product_list_overrides()
    server.product_set_override(PELMENI, "n", brand="b", size_text='1.3 ק"ג')
    server.product_delete_override(PELMENI)

    assert calls == [
        ("lookup", ([PELMENI], True)),
        ("list", None),
        ("set", (PELMENI, "n", {"brand": "b", "size_text": '1.3 ק"ג', "note": None})),
        ("delete", PELMENI),
    ]


def test_chp_is_off_by_default_and_has_safe_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in __import__("os").environ if k.startswith("PRODUCT_LOOKUP_")]:
        monkeypatch.delenv(key, raising=False)

    settings = Settings(_env_file=None)

    assert settings.chp_enabled is False and settings.allow_writes is False
    assert settings.chp_delay_seconds >= 1 and settings.max_barcodes_per_call == 30

def test_not_found_from_the_old_request_is_asked_again(tmp_path) -> None:
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)
    cache = CacheStore(tmp_path / "cache.json")
    cache.save({PELMENI: {"product": None, "source": "chp", "fetched_at": now.isoformat()}})
    provider = FakeProvider({})
    service = LookupService(
        overrides=OverrideStore(tmp_path / "overrides.json"), cache=cache, providers=[provider], now=lambda: now
    )

    service.lookup([PELMENI])
    service.lookup([PELMENI])

    assert provider.calls == [PELMENI]
