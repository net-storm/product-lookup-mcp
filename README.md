# product-lookup-mcp

MCP stdio server that finds a product's **name, brand and package size by barcode**. It is a separate project from the Drebedengi server and is meant to help fill in receipt lines ("Хлеб, 750 г", "Пельмени, 1.3 кг").

**Names and sizes only. Prices are never read or stored.**

## How answers are produced

For every barcode, in this order:

1. **overrides** (`data/overrides.json`): hand-made corrections. They always win. Example: a site said 600 g, the package says 1.3 kg.
2. **cache** (`data/cache.json`): earlier online answers. A found product is kept until you ask again with `refresh=true`; "not found" is remembered for 7 days.
3. **online provider** (off by default): only for barcodes that are not in 1 or 2, one request at a time with a pause between requests.

An answer is a **hint, not a fact**. Names and sizes found online can be wrong, so compare them with the receipt before use.

Store-internal codes (for example "Внутренний код 1661") are not barcodes (8-14 digits) and are never looked up.

## chp.co.il provider

Disabled unless `PRODUCT_LOOKUP_CHP_ENABLED=true`. The terms of chp.co.il forbid automatic scraping. The site owner has allowed personal use for names and package sizes (not prices); keep to that:

- only the page `<title>` is parsed (name, manufacturer/brand, size); the price tables are never parsed or stored;
- results are cached, so each barcode is requested once;
- requests are spaced by `PRODUCT_LOOKUP_CHP_DELAY_SECONDS` (default 1.5 s) and limited to 30 barcodes per call;
- `PRODUCT_LOOKUP_CHP_IMPERSONATE` (default `chrome`) makes `curl_cffi` look like a browser. Agree this with the site owner, or set it to an empty string if they prefer plain requests.

Install the optional dependency: `pip install -e ".[chp]"`.

The title format `CHP - השוואת מחירים בסופר של {name}, {size}[, (יצרן/מותג: {brand}, ברקוד: {code})]` was taken from page titles and addresses seen in search results; check the parser (`providers/chp.py: parse_title`) against a real page and adjust the regular expressions if the format differs.

## Tools

Read tools (always available):

- `product_lookup_barcodes` — up to 30 barcodes per call, optional `refresh`. Returns per barcode `status` (`found` / `not_found` / `invalid_barcode` / `disabled` / `error`), `source` (`override` / `cache` / `chp`), `name`, `brand`, `size_text`, `size_value`, `size_unit` (`g`, `kg`, `ml`, `l`, `pcs`).
- `product_list_overrides` — lists the hand-made corrections.

Write tools (require `PRODUCT_LOOKUP_ALLOW_WRITES=true`; they only write `overrides.json`):

- `product_set_override` — save a correction (`barcode`, `name`, `brand`, `size_text`, `note`).
- `product_delete_override` — delete a correction.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `PRODUCT_LOOKUP_DATA_DIR` | `data` | where `overrides.json` and `cache.json` live |
| `PRODUCT_LOOKUP_ALLOW_WRITES` | `false` | register the override write tools |
| `PRODUCT_LOOKUP_CHP_ENABLED` | `false` | use chp.co.il for unknown barcodes |
| `PRODUCT_LOOKUP_CHP_IMPERSONATE` | `chrome` | `curl_cffi` browser profile (empty = none) |
| `PRODUCT_LOOKUP_CHP_DELAY_SECONDS` | `1.5` | pause between online requests |
| `PRODUCT_LOOKUP_TIMEOUT_SECONDS` | `30` | timeout of one online request |
| `PRODUCT_LOOKUP_NOT_FOUND_TTL_DAYS` | `7` | how long "not found" is remembered |
| `PRODUCT_LOOKUP_MAX_BARCODES` | `30` | barcodes per call |

## MCP client config

```json
{
  "mcpServers": {
    "product-lookup": {
      "command": "uv",
      "args": ["--directory", "/path/to/product_lookup_mcp", "run", "product-lookup-mcp"],
      "env": {
        "PRODUCT_LOOKUP_DATA_DIR": "/path/to/product_lookup_data",
        "PRODUCT_LOOKUP_ALLOW_WRITES": "true",
        "PRODUCT_LOOKUP_CHP_ENABLED": "true"
      }
    }
  }
}
```

## Development

```bash
uv sync --extra dev
uv run --extra dev python -m pytest
```

The tests never touch the network: the online provider is replaced by a fake fetcher.
Do not print to stdout in server code; stdio MCP uses stdout for JSON-RPC messages.
