"""Call the core API as a demo user and print the answer.

DEVELOPMENT ONLY. Logs in through the dev-only client (like show_token.py), then sends the request
with the access token, the way the web app will.

Usage (from the repository root, with the local stack running):
    python scripts/dev/call_api.py dana /me
    python scripts/dev/call_api.py priya /companies/ember-roasters/me
    python scripts/dev/call_api.py priya /companies/corner-cup/me      # expect 403
"""

from __future__ import annotations

import json
import sys

import requests

from show_token import ENV_FILE, log_in, read_env

CORE_API_URL = "http://localhost:8001"


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    username, path = sys.argv[1], sys.argv[2]
    password = read_env(ENV_FILE).get("SEED_USER_PASSWORD")
    if not password:
        sys.exit("Add SEED_USER_PASSWORD to deploy/local/.env (see .env.example).")

    token = log_in(username, password)
    try:
        response = requests.get(CORE_API_URL + path, headers={"Authorization": f"Bearer {token}"}, timeout=10)
    except requests.ConnectionError:
        sys.exit(f"Cannot reach the core API at {CORE_API_URL}. Is the local stack running?")

    print(f"GET {path} as {username} -> {response.status_code}")
    try:
        print(json.dumps(response.json(), indent=2))
    except ValueError:
        print(response.text)


if __name__ == "__main__":
    main()
