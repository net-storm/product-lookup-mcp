from __future__ import annotations

import re

# Hebrew, Latin and Russian spellings -> normalized unit
_UNITS = {
    "גרם": "g", "גר": "g", "גר'": "g", "ג'": "g", "g": "g", "gr": "g", "г": "g", "гр": "g",
    'ק"ג': "kg", "ק״ג": "kg", "קג": "kg", "ק''ג": "kg", "kg": "kg", "кг": "kg",
    'מ"ל': "ml", "מ״ל": "ml", "מל": "ml", "ml": "ml", "мл": "ml",
    "ליטר": "l", "ל'": "l", "l": "l", "л": "l",
    "יח'": "pcs", "יחידות": "pcs", "יח": "pcs", "יחידה": "pcs", "pcs": "pcs", "шт": "pcs",
}

_SIZE_RE = re.compile(
    r"(?P<value>\d+(?:[.,]\d+)?)\s*(?P<unit>" + "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True)) + r")\.?\s*$",
    re.IGNORECASE,
)


def parse_size(text: str) -> tuple[float, str] | None:
    """'600 גרם' -> (600.0, 'g'); '1.3 ק"ג' -> (1.3, 'kg'); None when text is not a package size."""
    match = _SIZE_RE.search(text.strip())
    if not match:
        return None
    unit = _UNITS.get(match.group("unit").lower()) or _UNITS.get(match.group("unit"))
    if unit is None:
        return None
    return float(match.group("value").replace(",", ".")), unit
