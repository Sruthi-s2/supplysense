"""Copy the demo companies and people into the SupplySense database, with their business roles.

DEVELOPMENT ONLY. Run after seed_keycloak.py: it reads the companies' and people's Keycloak ids,
then writes companies.companies, companies.users, companies.memberships and companies.role_settings.

It connects as the restricted core_app account, so it goes through row-level security like the API does:
each company's rows are written with that company set as the context.

Safe to run more than once: anything that already exists is left as it is.

Usage (from the repository root, with the local stack running):
    python scripts/dev/seed_core_db.py
"""

from __future__ import annotations

import json
import sys

import psycopg

from seed_keycloak import ENV_FILE, ORGANIZATIONS, USERS, Admin, admin_token, read_env

# Business roles per company (ADR 0003: these live in our database, not in Keycloak).
MEMBERSHIPS = [
    ("ember-roasters", "priya", "owner"),
    ("ember-roasters", "leo", "ar"),
    ("ember-roasters", "dana", "ar"),
    ("corner-cup", "maya", "ap"),
    ("corner-cup", "dana", "ap"),
]

# Example adjustments of fixed roles (configuration, not customization).
ROLE_SETTINGS = [
    ("ember-roasters", "ar", "credit_note_limit", {"amount": 500, "currency": "USD"}),
    ("corner-cup", "ap", "payment_approval_limit", {"amount": 1000, "currency": "USD"}),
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

    print("\nsam has no company roles: platform admins manage companies, they do not work inside them.")


if __name__ == "__main__":
    main()
