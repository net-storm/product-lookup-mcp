import argparse
import base64
import random
from pathlib import Path
import requests

DESCRIPTION = "Retrieve product information from CHP.co.il"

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


def get_product(barcode):
    """Retrieve product information by barcode."""

    params = {
          "term" : barcode
        , "from" : 0
        , "u"    : random.random()
        , "shopping_address"           : ""
        , "shopping_address_city_id"   : 0
        , "shopping_address_street_id" : 0
    }

    response = requests.get(URL, params=params, headers=HEADERS, timeout=15)
    response.raise_for_status()
    return response.json()


def save_image(image_data, barcode, output_dir):
    """Save product image from Base64 data."""

    if not image_data:
        print("Image not available.")
        return

    try:
        if "," in image_data:
            image_data = image_data.split(",", 1)[1]

        image_bytes = base64.b64decode(image_data)

        output_dir.mkdir(parents=True, exist_ok=True)

        filename = output_dir / f"{barcode}.jpg"
        filename.write_bytes(image_bytes)

        print(f"Image saved: {filename}")

    except Exception as error:
        print(f"Image saving error: {error}")


def main():
    parser = argparse.ArgumentParser(description=DESCRIPTION)

    parser.add_argument("barcode", help="Product barcode")

    parser.add_argument("-i", "--image", action="store_true", 
        help="Download product image"
    )
    parser.add_argument("-o", "--output", type=Path, default=Path.cwd(), 
        help="Image output directory (default: current directory)",
    )

    args = parser.parse_args()

    try:
        items = get_product(args.barcode)

        if not items:
            print("Product not found.")
            return

        for item in items:
            parts = item.get("parts", {})
            price_range = parts.get("price_range") or []

            print(f"ID: {item.get('id')}")
            print(
                "Name:",
                parts.get("name_and_contents") or item.get("label"),
            )
            print(
                "Manufacturer and barcode:",
                parts.get("manufacturer_and_barcode"),
            )
            print(
                "Price range (₪):",
                " - ".join(map(str, price_range))
                if price_range else "No data",
            )
            print(
                "Image available:",
                "Yes" if parts.get("small_image") else "No",
            )

            if args.image:
                save_image(
                    parts.get("small_image"),
                    args.barcode,
                    args.output,
                )

            print("-" * 40)

    except requests.RequestException as error:
        print(f"HTTP request error: {error}")

    except ValueError as error:
        print(f"Response processing error: {error}")


if __name__ == "__main__":
    main()
