"""The generator's pure steps on a tiny made-up dataset (no database, no Keycloak, no Excel file).

Run from the repository root:  python -m pytest scripts/dev
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pandas as pd

import generate_demo_companies as gen


def dataset() -> pd.DataFrame:
    rows = []
    # A Dutch wholesaler: 6 orders over two months; a smaller Dutch shop; a German shop; noise to be cleaned out.
    for n in range(6):
        rows.append(("5000%d" % n, "21212", "PACK OF 72 RETRO SPOT CAKE CASES", 24, datetime(2011, 10, 1) + timedelta(days=n * 10), 0.55, 14646, "Netherlands"))
        rows.append(("5000%d" % n, "84879", "ASSORTED COLOUR BIRD ORNAMENT", 32, datetime(2011, 10, 1) + timedelta(days=n * 10), 1.69, 14646, "Netherlands"))
    for n in range(5):
        rows.append(("6000%d" % n, "21212", "PACK OF 72 RETRO SPOT CAKE CASES", 1, datetime(2011, 11, 1 + n), 0.55, 15000, "Netherlands"))
        rows.append(("7000%d" % n, "22423", "REGENCY CAKESTAND 3 TIER", 2, datetime(2011, 11, 2 + n), 12.75, 12471, "Germany"))
    rows += [
        ("C70009", "22423", "REGENCY CAKESTAND 3 TIER", -1, datetime(2011, 12, 1), 12.75, 12471, "Germany"),  # cancellation
        ("70010", "POST", "POSTAGE", 1, datetime(2011, 12, 1), 18.0, 12471, "Germany"),                       # not a product
        ("70011", "22423", "REGENCY CAKESTAND 3 TIER", 2, datetime(2011, 12, 9), 12.75, None, "Germany"),     # no customer
        ("70012", "22423", "REGENCY CAKESTAND 3 TIER", 2, datetime(2011, 12, 9), 12.75, 12471, "Germany"),
    ]
    return pd.DataFrame(rows, columns=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price",
                                       "Customer ID", "Country"])


def test_cleaning_keeps_real_sales_of_the_last_months():
    df = gen.clean(dataset(), months=6)
    assert not df["Invoice"].str.startswith("C").any()
    assert "POST" not in set(df["StockCode"]) and df["Customer ID"].notna().all()


def test_the_biggest_customer_per_country_is_chosen():
    buyers = gen.choose_buyers(gen.clean(dataset(), 6), count=5)
    assert [(b["country"], b["customer_id"]) for b in buyers] == [("Netherlands", 14646), ("Germany", 12471)]


def test_orders_are_planned_with_shifted_dates_and_simulated_payment():
    df = gen.clean(dataset(), 6)
    buyers = gen.choose_buyers(df, count=5)
    today = date(2026, 11, 30)  # the dataset's last day (2011-12-09) becomes today
    plans = gen.plan_orders(df, buyers, today)
    assert len(plans) == 6 + 6 and plans == sorted(plans, key=lambda p: (p.day, p.invoice))
    assert max(p.day for p in plans) == today
    newest = [p for p in plans if p.day == today][0]
    assert newest.received_on is None and newest.paid_on is None  # still in transit
    old = plans[0]
    assert old.received_on == old.day + timedelta(days=2) and old.paid_on is not None and old.paid_on <= today
    assert old.lines[0][2] == Decimal(24) and old.lines[0][3] == Decimal("0.55")
    assert gen.plan_orders(df, buyers, today) == plans  # the same every time (fixed seed)


def test_payment_profiles_are_stable():
    assert gen.profile_for(14646) == gen.profile_for(14646) in gen.PROFILES
