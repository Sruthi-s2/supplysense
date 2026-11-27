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
| `seed_keycloak.py` | Creates the demo organizations (Ember Roasters, Corner Cup Cafes) and users (priya, leo, maya, dana, sam) in the `supplysense` realm. Safe to run more than once. |

Run from the repository root while the local stack is running:

```bash
python scripts/dev/seed_keycloak.py
```

All demo users share the password set as `SEED_USER_PASSWORD` in `deploy/local/.env`.
