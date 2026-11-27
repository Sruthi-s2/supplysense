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
| `seed_keycloak.py` | Creates the demo organizations (Ember Roasters, Corner Cup Cafes) and users (priya, leo, maya, dana, sam) in the `supplysense` realm. Also creates the dev-only login client `supplysense-dev-cli`. Safe to run more than once. |
| `show_token.py` | Logs in as demo users (default: priya and dana) through the dev-only client and prints the claims inside their access tokens, such as `organization` and realm roles. Decodes only; it does not verify the signature. |

Run from the repository root while the local stack is running:

```bash
python scripts/dev/seed_keycloak.py
python scripts/dev/show_token.py            # priya and dana
python scripts/dev/show_token.py sam leo    # any demo users
```

All demo users share the password set as `SEED_USER_PASSWORD` in `deploy/local/.env`.

`supplysense-dev-cli` accepts a username and password directly (password grant). That is convenient for local testing but not safe for production, so it is created by the seed script only and is never part of the realm file or any cloud environment.
