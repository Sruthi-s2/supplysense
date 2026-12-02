"""Create the read-only account behind "Try the live demo" on the landing page.

DEVELOPMENT ONLY (and for a public demo environment). Run after seed_keycloak.py and seed_core_db.py.

The account "demo" is a viewer at Ember Roasters: visitors can open every page and ask the AI agents, but the core
API refuses every change (viewers cannot create, approve or pay anything). Its password is shown on the landing page
on purpose, so it must be different from every other password: set DEMO_USER_PASSWORD in deploy/local/.env.

Running it again resets the password (in case a visitor changed it) and changes nothing else.

Usage (from the repository root, with the local stack running):
    python scripts/dev/seed_demo_visitor.py
"""

from __future__ import annotations

import sys

import psycopg

from seed_keycloak import ENV_FILE, Admin, admin_token, check_password_policy, read_env

USERNAME, EMAIL, FIRST, LAST = "demo", "demo@supplysense.example", "Demo", "Visitor"
COMPANY = "ember-roasters"


def main() -> None:
    env = read_env(ENV_FILE)
    password = env.get("DEMO_USER_PASSWORD")
    if not password:
        sys.exit("Add DEMO_USER_PASSWORD to deploy/local/.env (see .env.example).")
    if password == env.get("SEED_USER_PASSWORD"):
        sys.exit("DEMO_USER_PASSWORD is shown to visitors: it must differ from SEED_USER_PASSWORD.")
    check_password_policy(password)

    admin = Admin(admin_token(env["KEYCLOAK_ADMIN"], env["KEYCLOAK_ADMIN_PASSWORD"]))
    organization = admin.find_organization(COMPANY)
    if not organization:
        sys.exit(f"Organization {COMPANY} not found in Keycloak. Run scripts/dev/seed_keycloak.py first.")

    print("Keycloak (the login server)")
    user_id = admin.ensure_user(USERNAME, FIRST, LAST, EMAIL, password)
    response = admin.session.put(f"{admin.base}/users/{user_id}/reset-password", timeout=10,
                                 json={"type": "password", "value": password, "temporary": False})
    if response.status_code not in (200, 204):
        sys.exit(f"Could not set the demo password: {response.status_code} {response.text}")
    print("  = password set to DEMO_USER_PASSWORD")
    admin.ensure_member(organization["id"], "Ember Roasters", user_id, USERNAME)

    print("SupplySense database")
    dsn = f"postgresql://core_app:{env['CORE_DB_APP_PASSWORD']}@localhost:5432/{env.get('POSTGRES_DB', 'supplysense')}"
    with psycopg.connect(dsn, connect_timeout=3) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT company_id FROM companies.directory WHERE alias = %s", (COMPANY,))
        row = cursor.fetchone()
        if row is None:
            sys.exit(f"Company {COMPANY} not found. Run scripts/dev/seed_core_db.py first.")
        company_id = row[0]
        cursor.execute("SELECT set_config('app.company_id', %s, true), set_config('app.user_id', %s, true)",
                       (str(company_id), str(user_id)))
        cursor.execute("INSERT INTO companies.users (id, email, display_name) VALUES (%s, %s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (user_id, EMAIL, f"{FIRST} {LAST}"))
        cursor.execute("INSERT INTO companies.memberships (company_id, user_id, role) VALUES (%s, %s, 'viewer') "
                       "ON CONFLICT (company_id, user_id, role) DO UPDATE SET status = 'active'",
                       (company_id, user_id))
        print("  = demo is a viewer at Ember Roasters (read-only)")

    print("\nRestart the gateway so the landing page shows the demo: docker compose up -d gateway")


if __name__ == "__main__":
    main()
