"""Give Ember Roasters a catalogue (products it sells and the green beans it buys), with stock.

DEVELOPMENT ONLY. Run from the repository root with the stack up:
    python scripts/dev/seed_ember_catalogue.py
Safe to run again: products that already exist (same SKU) are left alone.
"""

import sys

import requests

from show_token import ENV_FILE, log_in, read_env

API = "http://localhost:8001/companies/ember-roasters"
# sku, name, unit, price, reorder level, stock on hand (low stock shows the Procurement agent something to do)
PRODUCTS = [
    ("ESP-HOUSE-1KG", "House espresso blend, 1 kg bags", "bag", 19.00, 20, 45),
    ("ESP-1KG", "Espresso blend, 1 kg bags", "bag", 19.00, 20, 30),
    ("DECAF-COL-1KG", "Decaf Colombia, 1 kg bags", "bag", 20.50, 10, 6),
    ("GUA-FILTER-1KG", "Guatemala filter roast, 1 kg bags", "bag", 17.00, 10, 25),
    ("HOLIDAY-1KG", "Holiday blend, 1 kg bags", "bag", 18.50, 10, 8),
    ("GB-ETH-YIR", "Ethiopia Yirgacheffe green beans", "kg", 9.10, 50, 35),
    ("GB-COL-HUI", "Colombia Huila green beans", "kg", 8.25, 50, 80),
    ("GB-BRA-SAN", "Brazil Santos green beans", "kg", 6.40, 40, 12),
    ("GB-KEN-AA", "Kenya AA green beans", "kg", 11.50, 20, 5),
]


def main() -> None:
    password = read_env(ENV_FILE).get("SEED_USER_PASSWORD")
    if not password:
        sys.exit("Add SEED_USER_PASSWORD to deploy/local/.env")
    headers = {"Authorization": f"Bearer {log_in('priya', password)}"}
    existing = {p["sku"] for p in requests.get(f"{API}/products", headers=headers, timeout=10).json()}
    for sku, name, unit, price, reorder, on_hand in PRODUCTS:
        if sku in existing:
            print(f"  = {sku} already exists")
            continue
        made = requests.post(f"{API}/products", headers=headers, timeout=10, json={
            "sku": sku, "name": name, "unit": unit, "unit_price": price, "reorder_level": reorder, "currency": "USD"})
        if made.status_code >= 400:
            print(f"  ! {sku}: {made.status_code} {made.text[:200]}")
            continue
        requests.post(f"{API}/products/{made.json()['id']}/stock-count", headers=headers, timeout=10,
                      json={"on_hand": on_hand})
        print(f"  + {sku} {name} ({on_hand} {unit} on hand)")


if __name__ == "__main__":
    main()
