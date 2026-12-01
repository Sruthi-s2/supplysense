"""Generate realistic demo companies from the UCI Online Retail II dataset (DEVELOPMENT ONLY).

What it builds
  - One wholesaler, "Giftwell Wholesale" (the UK gift-ware retailer in the dataset, given a made-up name), and its
    biggest wholesale customer in each of several countries as buyer companies (made-up names too).
  - A Keycloak organization and an owner login for each company, and the company, person and role in SupplySense.
  - Each buyer connected to Giftwell (both partner records, like an accepted connection request).
  - Catalogues: Giftwell's products (SKU = the dataset's StockCode) and each buyer's own catalogue of what it buys.
  - The last 6 months of real orders: every dataset invoice becomes the buyer's purchase order, sent to Giftwell,
    accepted, shipped and invoiced, then received and paid by the buyer. Dates are moved so the dataset's last
    day is today.

What is simulated (the dataset has no such data; say so in the report)
  - Payment behaviour: each buyer gets a payment profile (on time / a little late / slow), so recent invoices
    are still open or overdue for Collections.
  - A few short deliveries (about 1 order in 20 arrives a bag or two short), so matching has real exceptions.
  Everything is drawn from a fixed random seed: the same run gives the same data.

How: the orders go through the core API's own business rules (services and public functions), not raw SQL,
so numbering, hand-offs between companies, three-way matching and stock all behave exactly as in the app. Only
the dates are moved back afterwards.

Usage (from the repository root, local stack running, after seed_keycloak.py and seed_core_db.py):
    python scripts/dev/generate_demo_companies.py
Needs data/raw/online_retail_II.xlsx (see data/README.md). Safe to run again: existing companies and orders are
skipped. --skip-keycloak makes up ids instead of creating logins (for testing without Keycloak).
"""

from __future__ import annotations

import argparse
import hashlib
import random
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "core-api"))

DATASET = ROOT / "data" / "raw" / "online_retail_II.xlsx"
CACHE = ROOT / "data" / "processed" / "online_retail_recent.csv.gz"
SEED = 2026
MONTHS = 6
PAYMENT_TERMS_DAYS = 30
CURRENCY = "GBP"  # the dataset's prices are in pounds sterling

SELLER = {"alias": "giftwell-wholesale", "name": "Giftwell Wholesale", "person": ("grace", "Grace", "Holloway")}

# Made-up names for the biggest customer in each country, and its owner.
BUYERS_BY_COUNTRY = {
    "United Kingdom": ("bramble-lane-gifts", "Bramble Lane Gifts", ("oliver", "Oliver", "Bennett")),
    "Netherlands": ("tulp-en-twijn", "Tulp & Twijn Cadeaus", ("sanne", "Sanne", "de Vries")),
    "EIRE": ("shamrock-home", "Shamrock Home & Gift", ("aoife", "Aoife", "Byrne")),
    "Australia": ("wattle-street-gifts", "Wattle Street Gifts", ("jack", "Jack", "Taylor")),
    "Sweden": ("lingon-hem", "Lingon Hem & Present", ("elin", "Elin", "Lindqvist")),
    "Germany": ("lindenhof-geschenke", "Lindenhof Geschenke", ("lena", "Lena", "Fischer")),
    "Norway": ("fjordlys-gaver", "Fjordlys Gaver", ("ingrid", "Ingrid", "Haugen")),
    "Belgium": ("maison-lumiere", "Maison Lumière Cadeaux", ("louis", "Louis", "Dubois")),
    "Channel Islands": ("harbour-light-gifts", "Harbour Light Gifts", ("tom", "Tom", "Le Page")),
    "France": ("maison-cadeau", "Maison Cadeau", ("camille", "Camille", "Martin")),
    "Switzerland": ("edelweiss-geschenkhaus", "Edelweiss Geschenkhaus", ("noah", "Noah", "Keller")),
    "Spain": ("casa-regalo", "Casa Regalo", ("lucia", "Lucía", "García")),
}

# Payment behaviour (simulated): days from the due date the buyer pays, drawn per invoice.
PROFILES = {
    "on_time": (-6, 0),       # pays a few days early or on the day
    "a_bit_late": (3, 15),
    "slow": (15, 45),
}


# Reading the dataset ---------------------------------------------------------------

def load_recent(months: int = MONTHS) -> pd.DataFrame:
    """Clean sales lines of the last `months` months (cached after the first, slow Excel read)."""
    if CACHE.exists():
        df = pd.read_csv(CACHE, dtype={"Invoice": str, "StockCode": str}, parse_dates=["InvoiceDate"])
    else:
        if not DATASET.exists():
            sys.exit(f"Dataset not found: {DATASET}\nDownload it as described in data/README.md.")
        print("Reading the Excel file (about 20 seconds, once)...")
        df = pd.read_excel(DATASET, sheet_name="Year 2010-2011", dtype={"Invoice": str, "StockCode": str})
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(CACHE, index=False)
    return clean(df, months)


def clean(df: pd.DataFrame, months: int) -> pd.DataFrame:
    df = df.dropna(subset=["Customer ID"])
    df = df[~df["Invoice"].str.startswith("C") & (df["Quantity"] > 0) & (df["Price"] > 0)]
    df = df[df["StockCode"].str.match(r"^\d{5}[A-Za-z]{0,2}$")]  # real products only (no postage, fees, ...)
    end = df["InvoiceDate"].max()
    df = df[df["InvoiceDate"] >= end - pd.DateOffset(months=months)].copy()
    df["Customer ID"] = df["Customer ID"].astype(int)
    df["Description"] = df["Description"].fillna(df["StockCode"]).astype(str).str.strip()
    return df


def choose_buyers(df: pd.DataFrame, count: int, max_lines: int = 1500, min_orders: int = 5) -> list[dict]:
    """The biggest customer per country (with enough orders, not too many lines), biggest countries first."""
    stats = (df.assign(revenue=df["Quantity"] * df["Price"])
             .groupby(["Customer ID", "Country"])
             .agg(revenue=("revenue", "sum"), orders=("Invoice", "nunique"), lines=("Invoice", "size"))
             .reset_index())
    eligible = stats[(stats["orders"] >= min_orders) & (stats["lines"] <= max_lines)
                     & stats["Country"].isin(BUYERS_BY_COUNTRY)]
    best = eligible.sort_values("revenue", ascending=False).drop_duplicates("Country").head(count)
    return [{"customer_id": int(row["Customer ID"]), "country": row["Country"], "orders": int(row["orders"]),
             "revenue": float(row["revenue"])} for _, row in best.iterrows()]


def most_common(series: pd.Series):
    return series.mode().iloc[0]


def catalogue_for(lines: pd.DataFrame) -> pd.DataFrame:
    """One row per StockCode: the usual name and price, and how many were sold."""
    return (lines.groupby("StockCode")
            .agg(name=("Description", most_common), price=("Price", most_common), quantity=("Quantity", "sum"))
            .reset_index())


# The plan (pure, testable) -------------------------------------------------------

@dataclass
class OrderPlan:
    invoice: str                 # the dataset's invoice number
    buyer_alias: str
    day: date                    # the dataset's invoice date, moved so its last day is today
    lines: list[tuple[str, str, Decimal, Decimal]]  # (sku, description, quantity, unit price)
    received: dict[str, Decimal] = field(default_factory=dict)  # per sku; empty = not arrived yet
    received_on: date | None = None
    paid_on: date | None = None


def stable_random(*parts) -> random.Random:
    digest = hashlib.sha256(":".join(map(str, (SEED, *parts))).encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


def plan_orders(df: pd.DataFrame, buyers: list[dict], today: date) -> list[OrderPlan]:
    shift = today - df["InvoiceDate"].max().date()
    plans = []
    for buyer in buyers:
        alias = BUYERS_BY_COUNTRY[buyer["country"]][0]
        profile = profile_for(buyer["customer_id"])
        mine = df[df["Customer ID"] == buyer["customer_id"]]
        for invoice, rows in mine.groupby("Invoice", sort=True):
            grouped = rows.groupby("StockCode").agg(description=("Description", "first"), quantity=("Quantity", "sum"),
                                                     price=("Price", "first")).reset_index()
            day = rows["InvoiceDate"].iloc[0].date() + shift
            lines = [(r.StockCode, r.description[:500], Decimal(int(r.quantity)), Decimal(str(r.price)))
                     for r in grouped.itertuples()]
            plan = OrderPlan(str(invoice), alias, day, lines)
            rng = stable_random("order", invoice)
            arrival = day + timedelta(days=2)
            if arrival <= today:
                plan.received_on = arrival
                plan.received = {sku: quantity for sku, _, quantity, _ in lines}
                if rng.random() < 0.05:  # a short delivery
                    candidates = [sku for sku, _, quantity, _ in lines if quantity >= 4]
                    if candidates:
                        sku = rng.choice(candidates)
                        plan.received[sku] -= rng.choice((1, 2))
                low, high = PROFILES[profile]
                pay_day = day + timedelta(days=PAYMENT_TERMS_DAYS + rng.randint(low, high))
                plan.paid_on = pay_day if max(pay_day, arrival) <= today else None
            plans.append(plan)
    return sorted(plans, key=lambda p: (p.day, p.invoice))


def profile_for(customer_id: int) -> str:
    return stable_random("profile", customer_id).choices(list(PROFILES), weights=(5, 3, 2))[0]


# Logins (Keycloak) -----------------------------------------------------------------

def ensure_logins(companies: list[dict], skip: bool) -> None:
    """Fill each company's keycloak_org_id and its owner's user_id (made up with --skip-keycloak)."""
    if skip:
        for company in companies:
            company["org_id"] = str(uuid.uuid5(uuid.NAMESPACE_DNS, "org-" + company["alias"]))
            company["user_id"] = str(uuid.uuid5(uuid.NAMESPACE_DNS, "user-" + company["person"][0]))
        return
    from seed_keycloak import ENV_FILE, Admin, admin_token, read_env  # noqa: PLC0415

    env = read_env(ENV_FILE)
    admin = Admin(admin_token(env["KEYCLOAK_ADMIN"], env["KEYCLOAK_ADMIN_PASSWORD"]))
    print("Logins (Keycloak)")
    for company in companies:
        domain = f"{company['alias']}.example"
        company["org_id"] = admin.ensure_organization(company["alias"], company["name"], domain)
        username, first, last = company["person"]
        company["user_id"] = admin.ensure_user(username, first, last, f"{username}@{domain}", env["SEED_USER_PASSWORD"])
        admin.ensure_member(company["org_id"], company["name"], company["user_id"], username)


# Companies, people and connections (SupplySense database) -----------------------

def ensure_companies(connection, companies: list[dict]) -> None:
    from sqlalchemy import text  # noqa: PLC0415

    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    print("Companies")
    for company in companies:
        username, first, last = company["person"]
        user_id = uuid.UUID(company["user_id"])
        set_tenant_context(connection, user_id=user_id)
        connection.execute(text("INSERT INTO companies.users (id, email, display_name) VALUES (:id, :e, :n) "
                                "ON CONFLICT (id) DO NOTHING"),
                           {"id": user_id, "e": f"{username}@{company['alias']}.example", "n": f"{first} {last}"})
        existing = connection.execute(text("SELECT company_id FROM companies.directory WHERE alias = :a"),
                                      {"a": company["alias"]}).scalar_one_or_none()
        if existing:
            company["id"] = existing
            print(f"  = {company['name']} already exists")
            continue
        company["id"] = uuid.uuid4()
        set_tenant_context(connection, company_id=company["id"])
        connection.execute(text("INSERT INTO companies.companies (id, keycloak_org_id, alias, name) "
                                "VALUES (:id, :kc, :a, :n)"),
                           {"id": company["id"], "kc": company["org_id"], "a": company["alias"], "n": company["name"]})
        connection.execute(text("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (:c, :u, 'owner')"),
                           {"c": company["id"], "u": user_id})
        print(f"  + {company['name']} (owner {username})")


def connect(connection, seller: dict, buyer: dict) -> None:
    """Both partner records, connected, plus the accepted request kept as history (as accepting in the app)."""
    from sqlalchemy import text  # noqa: PLC0415

    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    def partner(owner: dict, other: dict, customer: bool, email: str | None):
        set_tenant_context(connection, company_id=owner["id"])
        return connection.execute(text(
            "INSERT INTO partners.partners (company_id, name, is_customer, is_supplier, linked_company_id, "
            "connection_status, currency, payment_terms_days, contact_email) "
            "VALUES (:c, :n, :cu, :su, :l, 'connected', :cur, :t, :e) "
            "ON CONFLICT (company_id, name) DO UPDATE SET linked_company_id = EXCLUDED.linked_company_id "
            "RETURNING id"),
            {"c": owner["id"], "n": other["name"], "cu": customer, "su": not customer, "l": other["id"],
             "cur": CURRENCY, "t": PAYMENT_TERMS_DAYS, "e": email}).scalar_one()

    buyer_email = f"{buyer['person'][0]}@{buyer['alias']}.example"  # where Giftwell's reminders go
    customer_record = partner(seller, buyer, True, buyer_email)
    buyer["supplier_partner_id"] = partner(buyer, seller, False, None)
    set_tenant_context(connection, company_id=seller["id"])
    already = connection.execute(text("SELECT 1 FROM partners.connection_requests WHERE from_company_id = :s "
                                      "AND to_company_id = :b"), {"s": seller["id"], "b": buyer["id"]}).first()
    if not already:
        connection.execute(text(
            "INSERT INTO partners.connection_requests (from_company_id, to_company_id, from_partner_id, as_customer, "
            "as_supplier, status, created_by, responded_at) VALUES (:s, :b, :p, true, false, 'accepted', :u, now())"),
            {"s": seller["id"], "b": buyer["id"], "p": customer_record, "u": uuid.UUID(seller["user_id"])})


def ensure_catalogue(connection, company: dict, products: pd.DataFrame, opening_stock: bool) -> dict[str, uuid.UUID]:
    """The company's products by SKU (created when missing). Giftwell starts with stock; buyers with none."""
    from sqlalchemy import text  # noqa: PLC0415

    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    set_tenant_context(connection, company_id=company["id"])
    existing = dict(connection.execute(text("SELECT sku, id FROM catalogue.products")).all())
    new = products[~products["StockCode"].isin(existing)]
    if len(new):
        connection.execute(text(
            "INSERT INTO catalogue.products (company_id, sku, name, unit, unit_price, currency, stock_on_hand, "
            "reorder_level) VALUES (:c, :sku, :name, 'each', :price, :cur, :stock, :reorder)"),
            [{"c": company["id"], "sku": row.StockCode, "name": row.name.title()[:300], "price": row.price,
              "cur": CURRENCY,
              # Enough for the six months' orders plus a small, varying buffer: busy items end up near reorder level.
              "stock": int(row.quantity) + stable_random("stock", row.StockCode).randint(4, 60) if opening_stock else 0,
              "reorder": max(int(row.quantity / MONTHS / 4), 6) if opening_stock else None}
             for row in new.itertuples()])
        existing = dict(connection.execute(text("SELECT sku, id FROM catalogue.products")).all())
    print(f"  {company['name']}: {len(existing)} products ({len(new)} new)")
    return existing


# Orders through the app's business rules -----------------------------------------

def context(connection, company: dict):
    from app.shared.auth import CompanyContext, Principal  # noqa: PLC0415
    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    username, first, last = company["person"]
    principal = Principal(user_id=uuid.UUID(company["user_id"]), username=username, email=None,
                          name=f"{first} {last}", organizations=frozenset({company["alias"]}), realm_roles=frozenset())
    set_tenant_context(connection, company_id=company["id"], user_id=principal.user_id)
    return CompanyContext(company_id=company["id"], alias=company["alias"], name=company["name"],
                          roles=frozenset({"owner"}), principal=principal, connection=connection)


def noon(day: date) -> datetime:
    return datetime.combine(day, time(12, 0), tzinfo=timezone.utc)


def import_order(connection, plan: OrderPlan, seller: dict, buyer: dict, products: dict) -> str:
    from sqlalchemy import text  # noqa: PLC0415

    from app.modules.payables import services as payables  # noqa: PLC0415
    from app.modules.purchasing import services as purchasing  # noqa: PLC0415
    from app.modules.purchasing.schemas import GoodsReceiptIn, LineIn, PurchaseOrderIn, ReceiptLineIn  # noqa: PLC0415
    from app.modules.sales import services as sales  # noqa: PLC0415
    from app.modules.sales.schemas import InvoiceCreateIn  # noqa: PLC0415

    note = f"Imported from Online Retail II invoice {plan.invoice}"
    as_buyer = context(connection, buyer)
    if connection.execute(text("SELECT 1 FROM purchasing.purchase_orders WHERE notes = :n"), {"n": note}).first():
        return "skipped"

    # The buyer orders and sends it; it arrives at Giftwell as a new sales order.
    lines = [LineIn(product_id=products[buyer["alias"]].get(sku), description=description, quantity=quantity,
                    unit="each", unit_price=price) for sku, description, quantity, price in plan.lines]
    po = purchasing.create_order(as_buyer, PurchaseOrderIn(partner_id=buyer["supplier_partner_id"],
                                                           expected_date=plan.day + timedelta(days=2), notes=note,
                                                           lines=lines))
    purchasing.submit_order(as_buyer, po.id)
    purchasing.send_order(as_buyer, po.id)

    # Giftwell accepts, ships and invoices (dated the dataset's invoice day); the invoice reaches the buyer.
    as_seller = context(connection, seller)
    so_id = connection.execute(text("SELECT id FROM sales.sales_orders WHERE source_purchase_order_id = :po"),
                               {"po": po.id}).scalar_one()
    sales.accept_order(as_seller, so_id)
    sales.ship_order(as_seller, so_id)
    invoice = sales.create_invoice(as_seller, so_id, InvoiceCreateIn(invoice_date=plan.day))
    sales.issue_invoice(as_seller, invoice.id)

    # The buyer records what arrived (matching runs again) and pays what the match allows.
    as_buyer = context(connection, buyer)
    if plan.received_on:
        po_lines = purchasing.get_order(as_buyer, po.id).lines  # same order as plan.lines (line 1, 2, ...)
        receipt = [ReceiptLineIn(purchase_order_line_id=po_line.id, quantity=plan.received[sku])
                   for po_line, (sku, _, _, _) in zip(po_lines, plan.lines) if plan.received.get(sku, 0) > 0]
        purchasing.receive_goods(as_buyer, po.id, GoodsReceiptIn(received_date=plan.received_on, lines=receipt))
    si_id = connection.execute(text("SELECT id FROM payables.supplier_invoices WHERE purchase_order_id = :po"),
                               {"po": po.id}).scalar_one()
    if plan.paid_on:
        payables.approve(as_buyer, si_id)
        payables.pay(as_buyer, si_id)

    backdate(connection, plan, seller, buyer, po.id, so_id, invoice.id, si_id)
    return "paid" if plan.paid_on else "received" if plan.received_on else "in transit"


def backdate(connection, plan: OrderPlan, seller: dict, buyer: dict, po_id, so_id, invoice_id, si_id) -> None:
    """The app stamped everything 'now': move each step to its day in the dataset's (shifted) timeline."""
    from sqlalchemy import text  # noqa: PLC0415

    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    ordered, invoiced = plan.day - timedelta(days=3), plan.day
    values = {"po": po_id, "so": so_id, "inv": invoice_id, "si": si_id, "od": ordered, "ot": noon(ordered),
              "at": noon(ordered + timedelta(days=1)), "st": noon(invoiced - timedelta(days=1)), "it": noon(invoiced),
              "rt": noon(plan.received_on) if plan.received_on else None,
              "pt": noon(plan.paid_on) if plan.paid_on else None}
    set_tenant_context(connection, company_id=buyer["id"])
    connection.execute(text("UPDATE purchasing.purchase_orders SET order_date = :od, created_at = :ot, approved_at = :ot, "
                            "sent_at = :ot, supplier_status_at = CAST(:it AS timestamptz), updated_at = COALESCE(CAST(:pt AS timestamptz), CAST(:rt AS timestamptz), CAST(:it AS timestamptz)) WHERE id = :po"),
                       values)
    connection.execute(text("UPDATE purchasing.goods_receipts SET created_at = CAST(:rt AS timestamptz) WHERE purchase_order_id = :po"), values)
    connection.execute(text("UPDATE payables.supplier_invoices SET created_at = CAST(:it AS timestamptz), matched_at = COALESCE(CAST(:rt AS timestamptz), CAST(:it AS timestamptz)), "
                            "approved_at = CASE WHEN approved_at IS NOT NULL THEN CAST(:pt AS timestamptz) END, "
                            "paid_at = CASE WHEN paid_at IS NOT NULL THEN CAST(:pt AS timestamptz) END, "
                            "updated_at = COALESCE(CAST(:pt AS timestamptz), CAST(:rt AS timestamptz), CAST(:it AS timestamptz)) WHERE id = :si"), values)
    set_tenant_context(connection, company_id=seller["id"])
    connection.execute(text("UPDATE sales.sales_orders SET order_date = :od, created_at = :ot, decided_at = :at, "
                            "shipped_at = :st, updated_at = CAST(:it AS timestamptz) WHERE id = :so"), values)
    connection.execute(text("UPDATE sales.customer_invoices SET created_at = CAST(:it AS timestamptz), issued_at = CAST(:it AS timestamptz), "
                            "paid_at = CASE WHEN paid_at IS NOT NULL THEN CAST(:pt AS timestamptz) END, "
                            "updated_at = COALESCE(CAST(:pt AS timestamptz), CAST(:it AS timestamptz)) WHERE id = :inv"), values)


# Main ------------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--companies", type=int, default=9, help="how many buyer companies (default 9)")
    parser.add_argument("--skip-keycloak", action="store_true", help="make up login ids (testing only)")
    parser.add_argument("--database-url", help="core_app connection (default: built from deploy/local/.env)")
    args = parser.parse_args()

    from sqlalchemy import create_engine  # noqa: PLC0415

    from seed_keycloak import ENV_FILE, read_env  # noqa: PLC0415

    url = args.database_url
    if not url:
        env = read_env(ENV_FILE)
        url = (f"postgresql+psycopg://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/"
               f"{env.get('POSTGRES_DB', 'supplysense')}")

    df = load_recent()
    buyers_found = choose_buyers(df, args.companies)
    today = date.today()
    seller = dict(SELLER)
    buyers = [{"alias": BUYERS_BY_COUNTRY[b["country"]][0], "name": BUYERS_BY_COUNTRY[b["country"]][1],
               "person": BUYERS_BY_COUNTRY[b["country"]][2], **b, "profile": profile_for(b["customer_id"])}
              for b in buyers_found]
    print(f"Dataset: {len(df):,} sales lines in the last {MONTHS} months; {len(buyers)} buyer companies chosen")
    ensure_logins([seller, *buyers], args.skip_keycloak)

    engine = create_engine(url)
    with engine.begin() as connection:
        ensure_companies(connection, [seller, *buyers])
        print("Connections")
        for buyer in buyers:
            connect(connection, seller, buyer)
            print(f"  + {buyer['name']} ({buyer['country']}) <-> {seller['name']}")
        print("Catalogues")
        chosen = df[df["Customer ID"].isin([b["customer_id"] for b in buyers])]
        products = {seller["alias"]: ensure_catalogue(connection, seller, catalogue_for(chosen), opening_stock=True)}
        for buyer in buyers:
            mine = chosen[chosen["Customer ID"] == buyer["customer_id"]]
            products[buyer["alias"]] = ensure_catalogue(connection, buyer, catalogue_for(mine), opening_stock=False)

    plans = plan_orders(chosen, buyers, today)
    print(f"Orders: {len(plans)} (one transaction each)")
    by_alias = {b["alias"]: b for b in buyers}
    counts: dict[str, int] = {}
    for number, plan in enumerate(plans, start=1):
        with engine.begin() as connection:
            outcome = import_order(connection, plan, seller, by_alias[plan.buyer_alias], products)
        counts[outcome] = counts.get(outcome, 0) + 1
        if number % 25 == 0 or number == len(plans):
            print(f"  {number}/{len(plans)} ... {counts}")
    engine.dispose()

    print("\nLogins (password: SEED_USER_PASSWORD from .env)")
    for company in [seller, *buyers]:
        profile = f"  payment profile: {company['profile']}" if "profile" in company else ""
        print(f"  {company['person'][0]:<8} owner of {company['name']:<26} /c/{company['alias']}{profile}")


if __name__ == "__main__":
    main()
