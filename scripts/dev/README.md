# Development scripts

Helper scripts for the **local** environment only. Never run them against a shared or cloud environment.

## Setup (once)

```bash
conda create -n supplysense python=3.12 -y
conda activate supplysense
pip install -r scripts/dev/requirements.txt
```

## Scripts

| Script | What it does |
| --- | --- |
| `seed_keycloak.py` | Creates the demo organizations (Ember Roasters, Corner Cup Cafes) and users (priya, leo, maya, dana, sam) in the `supplysense` realm. Also creates the dev-only login client `supplysense-dev-cli`, sets the gateway's client secret (`GATEWAY_CLIENT_SECRET`) and limits which realm roles appear in tokens. Safe to run more than once. |
| `seed_core_db.py` | Copies the demo companies and people into the SupplySense database and gives them their business roles (priya owner at Ember, leo AR and buyer, dana AR and sales at Ember and AP at Corner Cup, maya owner and AP at Corner Cup). Adds offline partners (Highland Coffee Growers, Blue Door Cafe, Dairy Fresh Co), connects Ember and Corner Cup, adds demo purchase orders in every status, with deliveries, and demo sales orders: Corner Cup's purchase orders arrive at Ember as sales orders (new, shipped, invoiced) and Ember has typed-in orders for Blue Door Cafe. It also adds supplier invoices — Ember's invoice arriving at Corner Cup, and bills typed in from Highland Coffee Growers and Dairy Fresh Co — and matches them with the core API's own three-way match code (so `sqlalchemy` is in requirements.txt), giving one paid bill and exceptions for missing goods and a high price. It records a late delivery of 28 of 30 Holiday blend bags at Corner Cup and adds a dispute about them: Ember has proposed a credit of 37.00, waiting for Corner Cup to accept. Blue Door Cafe also has an invoice about 17 days overdue: open Collections as an AR user and click "Send due reminders", then read the email in Mailpit (http://localhost:8025). Anything that already exists is skipped. Run after `seed_keycloak.py`. Safe to run more than once. |
| `seed_demo_visitor.py` | Creates `demo`, the read-only account behind "Try the live demo" on the landing page: a viewer at Ember Roasters (every page, no changes). Its password is `DEMO_USER_PASSWORD` from `.env`; it is shown to visitors, so it must differ from every other password. Running it again resets that password. Run after the two seed scripts, then restart the gateway. |
| `generate_demo_companies.py` | Builds about ten more companies from the Online Retail II dataset (download: `data/README.md`): Giftwell Wholesale (the dataset's UK gift-ware wholesaler, renamed) and its biggest customer in each of nine countries, with Keycloak logins (owner of each), connections, catalogues, and the last 6 months of real orders run through the app's own rules (PO → sales order → shipment → invoice → delivery → three-way match → payment), dated as if the dataset's last day were today. Payment behaviour and a few short deliveries are simulated from a fixed seed. Run after the two seed scripts; safe to run again. `python -m pytest scripts/dev` tests its data steps. |
| `call_api.py` | Logs in as a demo user and calls the core API with the token, e.g. `python scripts/dev/call_api.py dana /me`. |
| `show_token.py` | Logs in as demo users (default: priya and dana) through the dev-only client and prints the claims inside their access tokens, such as `organization` and realm roles. Decodes only; it does not verify the signature. |

Run from the repository root while the local stack is running:

```bash
python scripts/dev/seed_keycloak.py
python scripts/dev/seed_core_db.py
python scripts/dev/seed_demo_visitor.py   # the landing page's read-only live demo
python scripts/dev/show_token.py            # priya and dana
python scripts/dev/show_token.py sam leo    # any demo users
python scripts/dev/call_api.py dana /me
python scripts/dev/call_api.py priya /companies/ember-roasters/me
```

All demo users share the password set as `SEED_USER_PASSWORD` in `deploy/local/.env`.

`supplysense-dev-cli` accepts a username and password directly (password grant). That is convenient for local testing but not safe for production, so it is created by the seed script only and is never part of the realm file or any cloud environment.
