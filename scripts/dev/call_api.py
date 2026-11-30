"""Call the core API as a demo user and print the answer.

DEVELOPMENT ONLY. Logs in through the dev-only client (like show_token.py), then sends the request
with the access token, the way the web app will.

Usage (from the repository root, with the local stack running):
    python scripts/dev/call_api.py USER [METHOD] PATH [JSON_BODY]

    python scripts/dev/call_api.py dana /me
    python scripts/dev/call_api.py priya /companies/ember-roasters/me
    python scripts/dev/call_api.py priya /companies/corner-cup/me      # expect 403
    python scripts/dev/call_api.py priya POST /companies/ember-roasters/partners \
        '{"name": "Blue Door Cafe", "is_customer": true}'
"""

from __future__ import annotations

import json
import sys

import requests

from show_token import ENV_FILE, log_in, read_env

CORE_API_URL = "http://localhost:8001"


METHODS = {"GET", "POST", "PATCH", "PUT", "DELETE"}


def main() -> None:
    args = sys.argv[1:]
    if len(args) >= 2 and args[1].upper() in METHODS:
        username, method, rest = args[0], args[1].upper(), args[2:]
    else:
        username, method, rest = (args[0] if args else ""), "GET", args[1:]
    if not username or len(rest) not in (1, 2):
        sys.exit(__doc__)
    path = rest[0]
    try:
        body = json.loads(rest[1]) if len(rest) == 2 else None
    except json.JSONDecodeError as error:
        sys.exit(f"The body is not valid JSON: {error}")

    password = read_env(ENV_FILE).get("SEED_USER_PASSWORD")
    if not password:
        sys.exit("Add SEED_USER_PASSWORD to deploy/local/.env (see .env.example).")

    token = log_in(username, password)
    try:
        response = requests.request(method, CORE_API_URL + path, json=body,
                                    headers={"Authorization": f"Bearer {token}"}, timeout=10)
    except requests.ConnectionError:
        sys.exit(f"Cannot reach the core API at {CORE_API_URL}. Is the local stack running?")

    print(f"{method} {path} as {username} -> {response.status_code}")
    try:
        print(json.dumps(response.json(), indent=2))
    except ValueError:
        print(response.text)


if __name__ == "__main__":
    main()
