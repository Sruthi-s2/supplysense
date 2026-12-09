"""Fresh demo scenarios for another recording: run it, and every scenario of the demo is waiting again.

DEVELOPMENT ONLY. The base seed (seed_core_db.py) leaves anything that already exists alone, so once a demo
invoice has been approved or a dispute settled, running it again does not bring them back. This script runs the
same seeder with a new "lot" of the same scenarios, with new item names and invoice numbers, so nothing collides:

    Ember Roasters (as nina, AP)    a bill from Highland that matches at +1.8% (inside the 2% tolerance), waiting
                                    for approval; and a bill for beans that never arrived: an exception
    Ember Roasters (as sofia)       a new order from Corner Cup in Sales orders → To approve (Source: SupplySense)
    Ember Roasters (as ava, AR)     Blue Door's invoice about 17 days overdue: a reminder is due in Collections
    Corner Cup (as maya)            short delivery from Ember (28 of 30 bags) with a dispute: Ember proposed a credit,
                                    waiting for Maya to accept

It also marks any seeded documents between connected companies as coming from SupplySense (Source column).

Usage (from the repository root, with the local stack running; use a new number each time):
    python scripts/dev/seed_demo_round.py 2
"""

from __future__ import annotations

import sys

import psycopg

import seed_core_db as seed
from seed_keycloak import ENV_FILE, read_env


def round_data(lot: str) -> None:
    tag = f"lot {lot}"
    holiday = f"Holiday blend, 1 kg bags ({tag})"
    seed.PURCHASE_ORDERS = [
        # Received in full; the bill is 1.8% above the agreed price: inside the 2% tolerance, so it matches.
        ("ember-roasters", "Highland Coffee Growers", "leo", "priya", "received", 20,
         [(f"Ethiopia Yirgacheffe green beans ({tag})", 120, "kg", 9.10)], [[120]]),
        # Only the Colombia beans arrived; the bill charges the Brazil beans too: an exception.
        ("ember-roasters", "Highland Coffee Growers", "leo", "priya", "partially_received", 10,
         [(f"Colombia Huila green beans ({tag})", 100, "kg", 8.25), (f"Brazil Santos green beans ({tag})", 60, "kg", 6.40)],
         [[100, 0]]),
        # Corner Cup's new order to Ember: waits in Ember's Sales orders → To approve.
        ("corner-cup", "Ember Roasters", "maya", "maya", "sent", 1,
         [(f"House espresso blend, 1 kg bags ({tag})", 20, "bag", 18.00)], []),
        # Shipped and invoiced by Ember; 2 bags never arrived; disputed below.
        ("corner-cup", "Ember Roasters", "maya", "maya", "sent", 16,
         [(holiday, 30, "bag", 18.50)], []),
    ]
    seed.INCOMING_PROGRESS = {holiday: "invoiced"}
    # Invoiced 47 days ago on 30 days' terms: about 17 days overdue, so Collections has a reminder to send.
    seed.MANUAL_SALES_ORDERS = [
        ("ember-roasters", "Blue Door Cafe", f"Email order ({tag})", "invoiced", 50,
         [(f"Espresso blend, 1 kg bags ({tag})", 12, "bag", 19.00)]),
    ]
    seed.SUPPLIER_INVOICES = [
        ("ember-roasters", f"Ethiopia Yirgacheffe green beans ({tag})", f"HCG-{lot}01", 5, [(120, 9.26)], False),
        ("ember-roasters", f"Colombia Huila green beans ({tag})", f"HCG-{lot}02", 3, [(100, 8.25), (60, 6.40)], False),
    ]
    seed.LATE_DELIVERIES = [("corner-cup", holiday, [28], "maya")]
    seed.DISPUTES = [
        ("corner-cup", "ember-roasters", holiday, "short_delivery",
         "Only 28 of the 30 bags arrived; the delivery note confirms 28.", 37.00, "maya",
         37.00, "Sorry about that, the last 2 bags were left in our van. Here is a credit for them.", "dana"),
    ]


def mark_channels(env, company_ids) -> None:
    """Documents that came from a connected company show Source "SupplySense" (seeds before migration 0018 did not)."""
    dsn = f"postgresql://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/{env.get('POSTGRES_DB', 'supplysense')}"
    with psycopg.connect(dsn, connect_timeout=3) as connection, connection.cursor() as cursor:
        for alias, company_id in company_ids.items():
            seed.set_context(cursor, company_id=company_id)
            cursor.execute("UPDATE sales.sales_orders SET channel = 'supplysense' "
                           "WHERE source_purchase_order_id IS NOT NULL AND channel = 'manual'")
            orders = cursor.rowcount
            cursor.execute("UPDATE payables.supplier_invoices SET channel = 'supplysense' "
                           "WHERE source_invoice_id IS NOT NULL AND channel = 'manual'")
            if orders or cursor.rowcount:
                print(f"  ~ {alias}: Source set to SupplySense on {orders} order(s), {cursor.rowcount} bill(s)")


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit("Usage: python scripts/dev/seed_demo_round.py <lot number, e.g. 2>  (use a new number each time)")
    round_data(sys.argv[1])
    env = read_env(ENV_FILE)
    match_and_pay = seed.match_and_pay

    def then_mark(env_, company_ids, people):  # runs after everything is written
        match_and_pay(env_, company_ids, people)
        print("Source of connected documents")
        mark_channels(env_, company_ids)

    seed.match_and_pay = then_mark
    seed.main()
    print(f"\nLot {sys.argv[1]} is ready. Run it again with a new number for the next recording.")


if __name__ == "__main__":
    main()
