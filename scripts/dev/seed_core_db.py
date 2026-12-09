"""Copy the demo companies and people into the SupplySense database, with their business roles and partners.

DEVELOPMENT ONLY. Run after seed_keycloak.py: it reads the companies' and people's Keycloak ids,
then writes companies.companies, companies.users, companies.memberships, companies.role_settings,
partners.partners, partners.connection_requests, demo purchase orders with their deliveries, demo sales
orders with their invoices (including Corner Cup's purchase orders arriving at Ember Roasters), and demo
supplier invoices, matched with the core API's own three-way match (services/core-api/app/modules/payables),
and a dispute between Corner Cup and Ember waiting for Corner Cup's decision.

It connects as the restricted core_app account, so it goes through row-level security like the API does:
each company's rows are written with that company set as the context.

Safe to run more than once: anything that already exists is left as it is.

Usage (from the repository root, with the local stack running):
    python scripts/dev/seed_core_db.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg

from seed_keycloak import ENV_FILE, ORGANIZATIONS, USERS, Admin, admin_token, read_env

# Business roles per company (ADR 0003: these live in our database, not in Keycloak).
MEMBERSHIPS = [
    ("ember-roasters", "priya", "owner"),
    ("ember-roasters", "leo", "ar"),
    ("ember-roasters", "leo", "buyer"),   # also orders the green beans, so the approval step can be shown
    ("ember-roasters", "dana", "ar"),
    ("ember-roasters", "dana", "sales"),  # takes customers' orders, so accepting and shipping can be shown
    ("corner-cup", "maya", "owner"),
    ("corner-cup", "maya", "ap"),
    ("corner-cup", "dana", "ap"),
    ("ember-roasters", "omar", "admin"),
    ("ember-roasters", "ava", "ar"),
    ("ember-roasters", "sofia", "sales"),
    ("ember-roasters", "ben", "buyer"),
    ("ember-roasters", "nina", "ap"),
]

# Example adjustments of fixed roles (configuration, not customization).
ROLE_SETTINGS = [
    ("ember-roasters", "ar", "credit_note_limit", {"amount": 500, "currency": "USD"}),
    ("corner-cup", "ap", "payment_approval_limit", {"amount": 1000, "currency": "USD"}),
    ("ember-roasters", "buyer", "po_approval_limit", {"amount": 1000, "currency": "USD"}),  # the default, made visible
]


# Offline partners: businesses that are not on SupplySense.
OFFLINE_PARTNERS = [
    # company, name, customer, supplier, payment terms (days), credit limit, contact email
    ("ember-roasters", "Highland Coffee Growers", False, True, 45, None, "orders@highland-coffee.example"),
    ("ember-roasters", "Blue Door Cafe", True, False, 30, 2500, "accounts@bluedoor.example"),
    ("corner-cup", "Dairy Fresh Co", False, True, 14, None, "billing@dairyfresh.example"),
]

# Connected companies: (sender, receiver, how the sender sees the receiver: customer, supplier).
# Ember sells coffee beans to Corner Cup, and buys pastries for its tasting room from Corner Cup.
CONNECTIONS = [
    ("ember-roasters", "corner-cup", True, True),
]


# Demo purchase orders: (company, supplier, buyer, approver, status, days ago, lines, deliveries).
# A line is (description, quantity, unit, unit price); a delivery lists the quantity per line that arrived.
# Above 1000 a buyer's order needs the owner's approval, so the big ones show Priya as approver.
PURCHASE_ORDERS = [
    ("ember-roasters", "Highland Coffee Growers", "leo", "priya", "received", 40,
     [("Ethiopia Yirgacheffe green beans", 120, "kg", 9.10)], [[120]]),
    ("ember-roasters", "Highland Coffee Growers", "leo", "priya", "partially_received", 12,
     [("Colombia Huila green beans", 100, "kg", 8.25), ("Brazil Santos green beans", 60, "kg", 6.40)], [[100, 0]]),
    ("ember-roasters", "Highland Coffee Growers", "leo", None, "pending_approval", 2,
     [("Guatemala Antigua green beans", 200, "kg", 7.80)], []),
    ("ember-roasters", "Highland Coffee Growers", "leo", None, "draft", 0,
     [("Kenya AA green beans", 25, "kg", 11.50)], []),
    ("corner-cup", "Ember Roasters", "maya", "maya", "sent", 3,
     [("House espresso blend, 1 kg bags", 40, "bag", 18.00), ("Decaf Colombia, 1 kg bags", 10, "bag", 19.50)], []),
    ("corner-cup", "Dairy Fresh Co", "maya", "maya", "received", 20,
     [("Whole milk", 300, "l", 1.10), ("Oat milk", 120, "l", 2.40)], [[200, 120], [100, 0]]),
    ("corner-cup", "Ember Roasters", "maya", "maya", "sent", 9,
     [("Guatemala filter roast, 1 kg bags", 20, "bag", 17.00)], []),
    ("corner-cup", "Ember Roasters", "maya", "maya", "sent", 16,
     [("Holiday blend, 1 kg bags", 30, "bag", 18.50)], []),
]

# How far the supplier has taken each purchase order that reached it through SupplySense, keyed by the PO's
# first line. Anything not listed stays "new" (waiting for the supplier to accept or reject it).
INCOMING_PROGRESS = {
    "Guatemala filter roast, 1 kg bags": "shipped",
    "Holiday blend, 1 kg bags": "invoiced",
}

# Sales orders typed in for offline customers: (company, customer, their reference, status, days ago, lines).
MANUAL_SALES_ORDERS = [
    ("ember-roasters", "Blue Door Cafe", "Phone order 18 Nov", "invoiced", 12,
     [("House espresso blend, 1 kg bags", 12, "bag", 19.00)]),
    ("ember-roasters", "Blue Door Cafe", "Email 28 Nov", "accepted", 2,
     [("Decaf Colombia, 1 kg bags", 6, "bag", 20.50)]),
    # Invoiced 47 days ago on 30 days' terms: about 17 days overdue, so Collections has a reminder to send.
    ("ember-roasters", "Blue Door Cafe", "Email 15 Oct", "invoiced", 50,
     [("Espresso blend, 1 kg bags", 12, "bag", 19.00)]),
]
SELLER = {"ember-roasters": ("dana", "dana")}  # company -> (who handles orders, who invoices)

# Bills typed in from offline suppliers: (company, PO's first line, their invoice number, days ago,
# billed (quantity, unit price) per PO line, paid?). Matched after seeding; "paid" ones are then approved and paid.
SUPPLIER_INVOICES = [
    # +1.6% on the price: inside the 2% tolerance, so it matches; already paid.
    ("ember-roasters", "Ethiopia Yirgacheffe green beans", "HCG-2207", 30, [(120, 9.25)], True),
    # Bills the Brazil beans too, but they have not arrived: an exception that pays only the Colombia beans.
    ("ember-roasters", "Colombia Huila green beans", "HCG-2231", 5, [(100, 8.25), (60, 6.40)], False),
    # Oat milk 6% above the agreed price: an exception that pays the PO price.
    ("corner-cup", "Whole milk", "DF-7781", 10, [(300, 1.10), (120, 2.55)], False),
]
PAYER = {"ember-roasters": "priya", "corner-cup": "maya"}  # approves and pays the demo bills that are paid

# Late deliveries to record on existing demo POs: (company, PO's first line, received per line, who).
LATE_DELIVERIES = [
    ("corner-cup", "Holiday blend, 1 kg bags", [28], "maya"),  # 2 of 30 bags never arrived
]

# Disputes: (buyer, seller, buyer's PO first line, reason, what happened, claimed, raised by,
#            seller's proposed credit, proposal message, proposed by). They wait for the buyer to decide.
DISPUTES = [
    ("corner-cup", "ember-roasters", "Holiday blend, 1 kg bags", "short_delivery",
     "Only 28 of the 30 bags arrived; the delivery note confirms 28.", 37.00, "maya",
     37.00, "Sorry about that — the last 2 bags were left in our van. Here is a credit for them.", "dana"),
]


def set_context(cursor, company_id=None, user_id=None) -> None:
    cursor.execute("SELECT set_config('app.company_id', %s, true), set_config('app.user_id', %s, true)",
                   (str(company_id or ""), str(user_id or "")))


def report(cursor, created: str, existing: str) -> None:
    print(f"  + {created}" if cursor.rowcount else f"  = {existing}")


def main() -> None:
    env = read_env(ENV_FILE)
    if "CORE_DB_APP_PASSWORD" not in env:
        sys.exit("Add CORE_DB_APP_PASSWORD to deploy/local/.env (see .env.example).")

    admin = Admin(admin_token(env["KEYCLOAK_ADMIN"], env["KEYCLOAK_ADMIN_PASSWORD"]))
    org_ids = {}
    for org in ORGANIZATIONS:
        found = admin.find_organization(org["alias"])
        if not found:
            sys.exit(f"Organization {org['alias']} not found in Keycloak. Run scripts/dev/seed_keycloak.py first.")
        org_ids[org["alias"]] = found["id"]
    people = {}
    for username, first, last, email, *_ in USERS:
        found = admin.find_user(username)
        if not found:
            sys.exit(f"User {username} not found in Keycloak. Run scripts/dev/seed_keycloak.py first.")
        people[username] = (found["id"], email, f"{first} {last}")

    dsn = f"postgresql://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/{env.get('POSTGRES_DB', 'supplysense')}"
    try:
        connection = psycopg.connect(dsn, connect_timeout=3)
    except psycopg.OperationalError as error:
        sys.exit(f"Cannot connect to PostgreSQL on localhost:5432 as core_app: {error}")

    with connection, connection.cursor() as cursor:
        print("Companies")
        company_ids = {}
        for org in ORGANIZATIONS:
            set_context(cursor, user_id=None)
            cursor.execute("SELECT gen_random_uuid()")
            new_id = cursor.fetchone()[0]
            set_context(cursor, company_id=new_id)  # a new company is written with its own id as context
            cursor.execute(
                "INSERT INTO companies.companies (id, keycloak_org_id, alias, name) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (alias) DO NOTHING",
                (new_id, org_ids[org["alias"]], org["alias"], org["name"]),
            )
            report(cursor, f"company {org['name']}", f"company {org['name']} already exists")
            if cursor.rowcount:
                company_ids[org["alias"]] = new_id

        print("People")
        for username, (user_id, email, name) in people.items():
            set_context(cursor, user_id=user_id)  # ON CONFLICT needs the row to be visible: the person's own row
            cursor.execute(
                "INSERT INTO companies.users (id, email, display_name) VALUES (%s, %s, %s) ON CONFLICT (id) DO NOTHING",
                (user_id, email, name),
            )
            report(cursor, f"person {username}", f"person {username} already exists")

        # Existing companies are found through their members' context (row-level security).
        for alias in org_ids:
            if alias not in company_ids:
                owner = next(user for company, user, _ in MEMBERSHIPS if company == alias)
                set_context(cursor, user_id=people[owner][0])
                cursor.execute("SELECT id FROM companies.companies WHERE alias = %s", (alias,))
                row = cursor.fetchone()
                if row is None:
                    sys.exit(f"Company {alias} exists but cannot be read; reset the database (docker compose down -v).")
                company_ids[alias] = row[0]

        print("Roles")
        for alias, username, role in MEMBERSHIPS:
            set_context(cursor, company_id=company_ids[alias])
            cursor.execute(
                "INSERT INTO companies.memberships (company_id, user_id, role) VALUES (%s, %s, %s) "
                "ON CONFLICT (company_id, user_id, role) DO NOTHING",
                (company_ids[alias], people[username][0], role),
            )
            report(cursor, f"{username} is {role} at {alias}", f"{username} is already {role} at {alias}")

        print("Role settings")
        for alias, role, setting, value in ROLE_SETTINGS:
            set_context(cursor, company_id=company_ids[alias])
            cursor.execute(
                "INSERT INTO companies.role_settings (company_id, role, setting, value) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (company_id, role, setting) DO NOTHING",
                (company_ids[alias], role, setting, json.dumps(value)),
            )
            report(cursor, f"{alias} {role}: {setting} = {value}", f"{alias} {role}: {setting} already set")

        print("Offline partners")
        for alias, name, customer, supplier, terms, credit, email in OFFLINE_PARTNERS:
            set_context(cursor, company_id=company_ids[alias])
            cursor.execute(
                "INSERT INTO partners.partners (company_id, name, is_customer, is_supplier, payment_terms_days, "
                "credit_limit, contact_email) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (company_id, name) DO NOTHING",
                (company_ids[alias], name, customer, supplier, terms, credit, email),
            )
            report(cursor, f"{alias}: {name}", f"{alias}: {name} already exists")

        print("Connected companies")
        for sender, receiver, as_customer, as_supplier in CONNECTIONS:
            connect(cursor, company_ids, people, sender, receiver, as_customer, as_supplier)

        print("Purchase orders")
        add_purchase_orders(cursor, company_ids, people)

        print("Sales orders")
        deliver_sent_purchase_orders(cursor, company_ids, people)
        add_manual_sales_orders(cursor, company_ids, people)

        print("Late deliveries")
        add_late_deliveries(cursor, company_ids, people)

        print("Supplier invoices")
        deliver_issued_invoices(cursor, company_ids)
        add_supplier_invoices(cursor, company_ids, people)

        print("Disputes")
        add_disputes(cursor, company_ids, people)

    match_and_pay(env, company_ids, people)

    print("\nsam has no company roles: platform admins manage companies, they do not work inside them.")


def company_name(cursor, company_id) -> str:
    cursor.execute("SELECT name FROM companies.directory WHERE company_id = %s", (company_id,))
    return cursor.fetchone()[0]


def link_partner(cursor, company_id, other_id, other_name, customer, supplier):
    """The company's partner record for the other company, connected. Reuses a record with the same name."""
    set_context(cursor, company_id=company_id)
    cursor.execute(
        "INSERT INTO partners.partners (company_id, name, is_customer, is_supplier, linked_company_id, "
        "connection_status) VALUES (%s, %s, %s, %s, %s, 'connected') "
        "ON CONFLICT (company_id, name) DO UPDATE SET linked_company_id = EXCLUDED.linked_company_id, "
        "connection_status = 'connected', is_customer = EXCLUDED.is_customer, is_supplier = EXCLUDED.is_supplier, "
        "status = 'active', updated_at = now() RETURNING id",
        (company_id, other_name, customer, supplier, other_id),
    )
    return cursor.fetchone()[0]


def connect(cursor, company_ids, people, sender, receiver, as_customer, as_supplier) -> None:
    """Connected on both sides, with an accepted request kept as history (like accepting in the app)."""
    sender_id, receiver_id = company_ids[sender], company_ids[receiver]
    set_context(cursor, company_id=sender_id)
    cursor.execute("SELECT 1 FROM partners.connection_requests WHERE from_company_id = %s AND to_company_id = %s "
                   "AND status = 'accepted'", (sender_id, receiver_id))
    if cursor.fetchone():
        print(f"  = {sender} and {receiver} already connected")
        return
    cursor.execute("UPDATE partners.connection_requests SET status = 'cancelled', responded_at = now() "
                   "WHERE from_company_id = %s AND to_company_id = %s AND status = 'pending'", (sender_id, receiver_id))

    sender_partner = link_partner(cursor, sender_id, receiver_id, company_name(cursor, receiver_id),
                                  as_customer, as_supplier)
    link_partner(cursor, receiver_id, sender_id, company_name(cursor, sender_id), as_supplier, as_customer)

    owner = next(user for company, user, role in MEMBERSHIPS if company == sender and role == "owner")
    set_context(cursor, company_id=sender_id)
    cursor.execute(
        "INSERT INTO partners.connection_requests (from_company_id, to_company_id, from_partner_id, as_customer, "
        "as_supplier, status, created_by, responded_at) VALUES (%s, %s, %s, %s, %s, 'accepted', %s, now())",
        (sender_id, receiver_id, sender_partner, as_customer, as_supplier, people[owner][0]),
    )
    print(f"  + {sender} and {receiver} connected")


def add_purchase_orders(cursor, company_ids, people) -> None:
    """Demo orders in every status. An order whose first line already exists in that company is left alone."""
    for alias, supplier, buyer, approver, status, days_ago, lines, deliveries in PURCHASE_ORDERS:
        company_id = company_ids[alias]
        set_context(cursor, company_id=company_id)
        cursor.execute("SELECT 1 FROM purchasing.purchase_order_lines WHERE description = %s", (lines[0][0],))
        if cursor.fetchone():
            print(f"  = {alias}: order for {lines[0][0]} already exists")
            continue
        cursor.execute("SELECT id, currency FROM partners.partners WHERE name = %s", (supplier,))
        partner_id, currency = cursor.fetchone()
        approved = approver is not None
        sent = status not in ("draft", "pending_approval", "approved")
        cursor.execute(
            "INSERT INTO purchasing.purchase_orders (company_id, number, partner_id, supplier_name, status, currency, "
            "order_date, expected_date, created_by, approved_by, approved_at, sent_at, created_at) "
            "VALUES (%(c)s, purchasing.next_number('PO'), %(p)s, %(s)s, %(status)s, %(cur)s, "
            "current_date - %(ago)s::int, current_date - %(ago)s::int + 14, %(buyer)s, %(approver)s, "
            "CASE WHEN %(approved)s::bool THEN now() - make_interval(days => %(ago)s::int) END, "
            "CASE WHEN %(sent)s::bool THEN now() - make_interval(days => %(ago)s::int) END, "
            "now() - make_interval(days => %(ago)s::int)) RETURNING id, number",
            {"c": company_id, "p": partner_id, "s": supplier, "status": status, "cur": currency, "ago": days_ago,
             "buyer": people[buyer][0], "approver": people[approver][0] if approved else None,
             "approved": approved, "sent": sent},
        )
        po_id, number = cursor.fetchone()
        line_ids = []
        for line_no, (description, quantity, unit, price) in enumerate(lines, start=1):
            cursor.execute(
                "INSERT INTO purchasing.purchase_order_lines (company_id, purchase_order_id, line_no, description, "
                "quantity, unit, unit_price) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (company_id, po_id, line_no, description, quantity, unit, price),
            )
            line_ids.append(cursor.fetchone()[0])
        for number_of_days, delivery in enumerate(deliveries):
            cursor.execute(
                "INSERT INTO purchasing.goods_receipts (company_id, number, purchase_order_id, received_date, created_by) "
                "VALUES (%s, purchasing.next_number('GR'), %s, current_date - %s::int, %s) RETURNING id",
                (company_id, po_id, max(days_ago - 7 - number_of_days * 3, 0), people[buyer][0]),
            )
            receipt_id = cursor.fetchone()[0]
            for line_id, quantity in zip(line_ids, delivery):
                if quantity:
                    cursor.execute(
                        "INSERT INTO purchasing.goods_receipt_lines (company_id, goods_receipt_id, purchase_order_line_id, "
                        "quantity) VALUES (%s, %s, %s, %s)",
                        (company_id, receipt_id, line_id, quantity),
                    )
        print(f"  + {alias}: {number} from {supplier} ({status.replace('_', ' ')})")



def deliver_sent_purchase_orders(cursor, company_ids, people) -> None:
    """Each sent PO to a connected supplier becomes the supplier's sales order, as the app does when a PO is sent.

    Written with the supplier as the context for its sales order and the buyer as the context for its PO
    (the same two steps as sales/public.py and purchasing/public.py). POs that already have one are skipped.
    """
    alias_of = {company_id: alias for alias, company_id in company_ids.items()}
    for buyer_alias, buyer_id in company_ids.items():
        set_context(cursor, company_id=buyer_id)
        cursor.execute(
            "SELECT po.id, po.number, po.currency, po.expected_date, po.notes, po.order_date, p.linked_company_id "
            "FROM purchasing.purchase_orders po JOIN partners.partners p ON p.id = po.partner_id "
            "WHERE p.connection_status = 'connected' AND po.supplier_status IS NULL "
            "AND po.status IN ('sent', 'partially_received', 'received') ORDER BY po.created_at"
        )
        for po_id, po_number, currency, expected, notes, order_date, supplier_id in cursor.fetchall():
            set_context(cursor, company_id=buyer_id)
            cursor.execute("SELECT id, description, quantity, unit, unit_price FROM purchasing.purchase_order_lines "
                           "WHERE purchase_order_id = %s ORDER BY line_no", (po_id,))
            lines = cursor.fetchall()
            supplier_alias = alias_of[supplier_id]
            progress = INCOMING_PROGRESS.get(lines[0][1], "new")
            seller, invoicer = (people[person][0] for person in SELLER[supplier_alias])

            set_context(cursor, company_id=supplier_id)
            cursor.execute("SELECT id, name, payment_terms_days FROM partners.partners "
                           "WHERE linked_company_id = %s AND connection_status = 'connected'", (buyer_id,))
            customer_id, customer_name, terms = cursor.fetchone()
            order_id, number = insert_sales_order(
                cursor, supplier_id, customer_id, customer_name, po_number, progress, order_date, currency,
                expected, notes, None, seller, [(d, q, u, p, line_id) for line_id, d, q, u, p in lines],
                source=(buyer_id, po_id),
            )
            if progress == "invoiced":
                insert_invoice(cursor, supplier_id, order_id, customer_id, customer_name, po_number, currency,
                               order_date, terms, invoicer)

            set_context(cursor, company_id=buyer_id)
            cursor.execute("UPDATE purchasing.purchase_orders SET supplier_status = %s, supplier_status_at = now() "
                           "WHERE id = %s", (progress, po_id))
            print(f"  + {supplier_alias}: {number} from {buyer_alias}'s {po_number} ({progress})")


def add_manual_sales_orders(cursor, company_ids, people) -> None:
    for alias, customer, reference, status, days_ago, lines in MANUAL_SALES_ORDERS:
        company_id = company_ids[alias]
        set_context(cursor, company_id=company_id)
        cursor.execute("SELECT 1 FROM sales.sales_orders WHERE customer_reference = %s", (reference,))
        if cursor.fetchone():
            print(f"  = {alias}: order '{reference}' already exists")
            continue
        cursor.execute("SELECT id, currency, payment_terms_days, current_date - %s::int FROM partners.partners "
                       "WHERE name = %s", (days_ago, customer))
        customer_id, currency, terms, order_date = cursor.fetchone()
        seller, invoicer = (people[person][0] for person in SELLER[alias])
        order_id, number = insert_sales_order(
            cursor, company_id, customer_id, customer, reference, status, order_date, currency, None, None,
            seller, seller, [(*line, None) for line in lines],
        )
        if status == "invoiced":
            insert_invoice(cursor, company_id, order_id, customer_id, customer, reference, currency, order_date,
                           terms, invoicer)
        print(f"  + {alias}: {number} for {customer} ({status})")


def insert_sales_order(cursor, company_id, customer_id, customer_name, reference, status, order_date, currency,
                       requested, notes, created_by, decided_by, lines, source=(None, None)):
    """lines: (description, quantity, unit, unit price, the customer's PO line id or None)."""
    decided = status != "new"
    shipped = status in ("shipped", "invoiced")
    cursor.execute(
        "INSERT INTO sales.sales_orders (company_id, number, partner_id, customer_name, customer_reference, status, "
        "currency, order_date, requested_date, notes, source_company_id, source_purchase_order_id, channel, created_by, "
        "decided_by, decided_at, shipped_at) VALUES (%(c)s, sales.next_number('SO'), %(p)s, %(n)s, %(ref)s, "
        "%(status)s, %(cur)s, %(date)s, %(req)s, %(notes)s, %(src_c)s, %(src_po)s, "
        "CASE WHEN %(src_po)s::uuid IS NULL THEN 'manual' ELSE 'supplysense' END, %(by)s, %(dec)s, "
        "CASE WHEN %(decided)s::bool THEN %(date)s::date + 1 END, "
        "CASE WHEN %(shipped)s::bool THEN %(date)s::date + 2 END) RETURNING id, number",
        {"c": company_id, "p": customer_id, "n": customer_name, "ref": reference, "status": status, "cur": currency,
         "date": order_date, "req": requested, "notes": notes, "src_c": source[0], "src_po": source[1],
         "by": created_by, "dec": decided_by if decided else None, "decided": decided, "shipped": shipped},
    )
    order_id, number = cursor.fetchone()
    for line_no, (description, quantity, unit, price, source_line) in enumerate(lines, start=1):
        cursor.execute(
            "INSERT INTO sales.sales_order_lines (company_id, sales_order_id, line_no, description, quantity, unit, "
            "unit_price, source_line_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (company_id, order_id, line_no, description, quantity, unit, price, source_line),
        )
    return order_id, number


def insert_invoice(cursor, company_id, order_id, customer_id, customer_name, reference, currency, order_date,
                   terms, issued_by) -> None:
    """An issued invoice for the whole order, dated the day after shipping."""
    cursor.execute(
        "INSERT INTO sales.customer_invoices (company_id, number, sales_order_id, partner_id, customer_name, "
        "customer_reference, status, currency, invoice_date, due_date, created_by, issued_by, issued_at) "
        "VALUES (%(c)s, sales.next_number('INV'), %(o)s, %(p)s, %(n)s, %(ref)s, 'issued', %(cur)s, "
        "%(date)s::date + 3, %(date)s::date + 3 + %(terms)s::int, %(by)s, %(by)s, %(date)s::date + 3) RETURNING id",
        {"c": company_id, "o": order_id, "p": customer_id, "n": customer_name, "ref": reference, "cur": currency,
         "date": order_date, "terms": terms, "by": issued_by},
    )
    invoice_id = cursor.fetchone()[0]
    cursor.execute(
        "INSERT INTO sales.customer_invoice_lines (company_id, invoice_id, line_no, sales_order_line_id, description, "
        "quantity, unit, unit_price) SELECT company_id, %s, line_no, id, description, quantity, unit, unit_price "
        "FROM sales.sales_order_lines WHERE sales_order_id = %s",
        (invoice_id, order_id),
    )



def deliver_issued_invoices(cursor, company_ids) -> None:
    """Each issued invoice to a connected customer becomes the customer's supplier invoice (as the app does).

    Written with status "received"; match_and_pay() then matches it with the app's own code.
    """
    for seller_alias, seller_id in company_ids.items():
        set_context(cursor, company_id=seller_id)
        cursor.execute(
            "SELECT i.id, i.number, i.currency, i.invoice_date, i.due_date, o.source_company_id, "
            "o.source_purchase_order_id FROM sales.customer_invoices i JOIN sales.sales_orders o ON o.id = i.sales_order_id "
            "WHERE i.status IN ('issued', 'paid') AND o.source_purchase_order_id IS NOT NULL ORDER BY i.created_at"
        )
        for invoice_id, number, currency, invoice_date, due_date, buyer_id, po_id in cursor.fetchall():
            set_context(cursor, company_id=seller_id)
            cursor.execute(
                "SELECT l.description, l.quantity, l.unit, l.unit_price, o.source_line_id "
                "FROM sales.customer_invoice_lines l LEFT JOIN sales.sales_order_lines o ON o.id = l.sales_order_line_id "
                "WHERE l.invoice_id = %s ORDER BY l.line_no", (invoice_id,))
            lines = cursor.fetchall()

            set_context(cursor, company_id=buyer_id)
            cursor.execute("SELECT 1 FROM payables.supplier_invoices WHERE source_invoice_id = %s", (invoice_id,))
            if cursor.fetchone():
                continue
            cursor.execute("SELECT id, name FROM partners.partners WHERE linked_company_id = %s "
                           "AND connection_status = 'connected'", (seller_id,))
            partner_id, supplier_name = cursor.fetchone()
            cursor.execute("SELECT number FROM purchasing.purchase_orders WHERE id = %s", (po_id,))
            po_number = cursor.fetchone()[0]
            si_id = insert_supplier_invoice(cursor, buyer_id, number, partner_id, supplier_name, po_id, po_number,
                                            currency, invoice_date, due_date, None, (seller_id, invoice_id))
            insert_supplier_invoice_lines(cursor, buyer_id, si_id,
                                          [(source_line, d, q, u, p) for d, q, u, p, source_line in lines])
            print(f"  + {next(a for a, i in company_ids.items() if i == buyer_id)}: {number} from {seller_alias}")


def add_supplier_invoices(cursor, company_ids, people) -> None:
    for alias, first_line, their_number, days_ago, billed, _ in SUPPLIER_INVOICES:
        company_id = company_ids[alias]
        set_context(cursor, company_id=company_id)
        cursor.execute(
            "SELECT po.id, po.number, po.partner_id, po.supplier_name, po.currency, p.payment_terms_days "
            "FROM purchasing.purchase_orders po JOIN purchasing.purchase_order_lines l ON l.purchase_order_id = po.id "
            "JOIN partners.partners p ON p.id = po.partner_id WHERE l.line_no = 1 AND l.description = %s",
            (first_line,))
        po_id, po_number, partner_id, supplier_name, currency, terms = cursor.fetchone()
        cursor.execute("SELECT 1 FROM payables.supplier_invoices WHERE partner_id = %s AND supplier_invoice_number = %s",
                       (partner_id, their_number))
        if cursor.fetchone():
            print(f"  = {alias}: {their_number} from {supplier_name} already exists")
            continue
        cursor.execute("SELECT id, description, unit FROM purchasing.purchase_order_lines "
                       "WHERE purchase_order_id = %s ORDER BY line_no", (po_id,))
        po_lines = cursor.fetchall()
        cursor.execute("SELECT current_date - %s::int, current_date - %s::int + %s::int", (days_ago, days_ago, terms))
        invoice_date, due_date = cursor.fetchone()
        si_id = insert_supplier_invoice(cursor, company_id, their_number, partner_id, supplier_name, po_id, po_number,
                                        currency, invoice_date, due_date, people[PAYER[alias]][0], (None, None))
        insert_supplier_invoice_lines(cursor, company_id, si_id, [
            (line_id, description, quantity, unit, price)
            for (line_id, description, unit), (quantity, price) in zip(po_lines, billed)
        ])
        print(f"  + {alias}: {their_number} from {supplier_name}")


def insert_supplier_invoice(cursor, company_id, their_number, partner_id, supplier_name, po_id, po_number, currency,
                            invoice_date, due_date, created_by, source):
    cursor.execute(
        "INSERT INTO payables.supplier_invoices (company_id, number, supplier_invoice_number, partner_id, supplier_name, "
        "purchase_order_id, purchase_order_number, currency, invoice_date, due_date, created_by, source_company_id, "
        "source_invoice_id, channel) VALUES (%s, payables.next_number('SI'), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "CASE WHEN %s::uuid IS NULL THEN 'manual' ELSE 'supplysense' END) RETURNING id",
        (company_id, their_number, partner_id, supplier_name, po_id, po_number, currency, invoice_date, due_date,
         created_by, *source, source[1]),
    )
    return cursor.fetchone()[0]


def insert_supplier_invoice_lines(cursor, company_id, invoice_id, lines) -> None:
    """lines: (PO line id or None, description, quantity, unit, unit price)."""
    for line_no, (po_line_id, description, quantity, unit, price) in enumerate(lines, start=1):
        cursor.execute(
            "INSERT INTO payables.supplier_invoice_lines (company_id, invoice_id, line_no, purchase_order_line_id, "
            "description, quantity, unit, unit_price) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (company_id, invoice_id, line_no, po_line_id, description, quantity, unit, price),
        )


def add_late_deliveries(cursor, company_ids, people) -> None:
    for alias, first_line, quantities, person in LATE_DELIVERIES:
        company_id = company_ids[alias]
        set_context(cursor, company_id=company_id)
        cursor.execute("SELECT po.id, po.number FROM purchasing.purchase_orders po JOIN purchasing.purchase_order_lines l "
                       "ON l.purchase_order_id = po.id WHERE l.line_no = 1 AND l.description = %s", (first_line,))
        po_id, po_number = cursor.fetchone()
        cursor.execute("SELECT 1 FROM purchasing.goods_receipts WHERE purchase_order_id = %s", (po_id,))
        if cursor.fetchone():
            print(f"  = {alias}: {po_number} already has a delivery")
            continue
        cursor.execute("INSERT INTO purchasing.goods_receipts (company_id, number, purchase_order_id, created_by) "
                       "VALUES (%s, purchasing.next_number('GR'), %s, %s) RETURNING id",
                       (company_id, po_id, people[person][0]))
        receipt_id = cursor.fetchone()[0]
        cursor.execute("SELECT id, quantity FROM purchasing.purchase_order_lines WHERE purchase_order_id = %s "
                       "ORDER BY line_no", (po_id,))
        lines = cursor.fetchall()
        for (line_id, _), quantity in zip(lines, quantities):
            cursor.execute("INSERT INTO purchasing.goods_receipt_lines (company_id, goods_receipt_id, "
                           "purchase_order_line_id, quantity) VALUES (%s, %s, %s, %s)",
                           (company_id, receipt_id, line_id, quantity))
        complete = all(quantity >= ordered for (_, ordered), quantity in zip(lines, quantities))
        cursor.execute("UPDATE purchasing.purchase_orders SET status = %s WHERE id = %s",
                       ("received" if complete else "partially_received", po_id))
        print(f"  + {alias}: delivery recorded on {po_number}")


def add_disputes(cursor, company_ids, people) -> None:
    """Raised by the buyer (buyer's context), answered by the seller (seller's context), like the app does."""
    for (buyer, seller, first_line, reason, description, claimed, raised_by,
         credit, proposal, proposed_by) in DISPUTES:
        buyer_id, seller_id = company_ids[buyer], company_ids[seller]
        set_context(cursor, company_id=buyer_id)
        cursor.execute(
            "SELECT si.id, si.number, si.supplier_invoice_number, si.supplier_name, si.purchase_order_number, "
            "si.currency, si.invoice_total, si.source_invoice_id FROM payables.supplier_invoices si "
            "JOIN purchasing.purchase_order_lines l ON l.purchase_order_id = si.purchase_order_id "
            "WHERE l.line_no = 1 AND l.description = %s AND si.source_company_id = %s", (first_line, seller_id))
        row = cursor.fetchone()
        if row is None:
            print(f"  ! {buyer}: no invoice from {seller} for {first_line}; skipped")
            continue
        si_id, si_number, their_number, seller_name, po_number, currency, total, seller_invoice_id = row
        cursor.execute("SELECT 1 FROM disputes.disputes WHERE supplier_invoice_id = %s", (si_id,))
        if cursor.fetchone():
            print(f"  = {buyer}: dispute about {si_number} already exists")
            continue
        cursor.execute(
            "INSERT INTO disputes.disputes (number, buyer_company_id, seller_company_id, buyer_name, seller_name, "
            "supplier_invoice_id, supplier_invoice_number, customer_invoice_id, customer_invoice_number, "
            "purchase_order_number, currency, invoice_total, reason, description, claimed_amount, raised_by) "
            "VALUES (disputes.next_number('DSP'), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id, number",
            (buyer_id, seller_id, company_name(cursor, buyer_id), seller_name, si_id, si_number, seller_invoice_id,
             their_number, po_number, currency, total, reason, description, claimed, people[raised_by][0]))
        dispute_id, number = cursor.fetchone()
        add_dispute_event(cursor, dispute_id, buyer_id, people[raised_by], "raised", claimed, description)

        set_context(cursor, company_id=seller_id)
        cursor.execute("UPDATE disputes.disputes SET status = 'proposed', proposed_credit = %s, updated_at = now() "
                       "WHERE id = %s", (credit, dispute_id))
        add_dispute_event(cursor, dispute_id, seller_id, people[proposed_by], "proposal", credit, proposal)
        print(f"  + {number}: {buyer} disputes {si_number}; {seller} proposed a credit of {credit:.2f}")


def add_dispute_event(cursor, dispute_id, company_id, person, kind, amount, message) -> None:
    user_id, _, name = person
    set_context(cursor, company_id=company_id)
    cursor.execute("INSERT INTO disputes.dispute_events (dispute_id, company_id, user_id, user_name, kind, amount, "
                   "message, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, clock_timestamp())",
                   (dispute_id, company_id, user_id, name, kind, amount, message))


def match_and_pay(env, company_ids, people) -> None:
    """Match every open supplier invoice with the core API's own code, then approve and pay the demo's paid ones."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "core-api"))
    from sqlalchemy import create_engine, text  # noqa: PLC0415  (only needed here)

    from app.modules.payables.public import rematch_open_invoices  # noqa: PLC0415
    from app.shared.tenancy import set_tenant_context  # noqa: PLC0415

    url = (f"postgresql+psycopg://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/"
           f"{env.get('POSTGRES_DB', 'supplysense')}")
    engine = create_engine(url)
    print("Matching supplier invoices")
    with engine.begin() as connection:
        for alias, company_id in company_ids.items():
            set_tenant_context(connection, company_id=company_id)
            count = rematch_open_invoices(connection)
            if count:
                print(f"  ~ {alias}: {count} open invoice(s) matched")
            for paid_alias, _, their_number, _, _, paid in SUPPLIER_INVOICES:
                if paid_alias != alias or not paid:
                    continue
                payer = people[PAYER[alias]][0]
                done = connection.execute(text(
                    "UPDATE payables.supplier_invoices SET status = 'paid', approved_by = :u, approved_at = now(), "
                    "paid_by = :u, paid_at = now(), paid_amount = payable_total WHERE supplier_invoice_number = :n "
                    "AND status = 'matched'"), {"u": payer, "n": their_number}).rowcount
                if done:
                    print(f"  + {alias}: {their_number} approved and paid")
    engine.dispose()


if __name__ == "__main__":
    main()
