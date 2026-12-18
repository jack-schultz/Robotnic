# This file is AI generated

"""
Send the bot's slash commands to its discordbotlist.com page.

Copies the commands currently registered with Discord, using REST only (no gateway
connection), so it is safe to run alongside the live bot. Run it again after commands change.
Reads TOKEN and DISCORDBOTLIST_TOKEN from .env in the current directory.

    python scripts/post_discordbotlist_commands.py --dry-run    # print, don't send
    python scripts/post_discordbotlist_commands.py
    docker compose exec -T robotnic python - < scripts/post_discordbotlist_commands.py
"""

import json
import os
import sys
from pathlib import Path

import dotenv
import requests

DISCORD_API = "https://discord.com/api/v10"
DBL_API = "https://discordbotlist.com/api/v1"
SLASH_COMMAND = 1


def load_env() -> None:
    # Path.cwd() covers `python - < script` (no __file__) inside the container at /app.
    candidates = [Path.cwd() / ".env"]
    if "__file__" in globals():
        candidates.append(Path(__file__).resolve().parent.parent / ".env")
    for path in candidates:
        if path.exists():
            dotenv.load_dotenv(path)
            break


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value or value == "TOKEN_HERE":
        sys.exit(f"No valid {name} found in .env")
    return value


def discord_get(path: str, token: str):
    resp = requests.get(f"{DISCORD_API}{path}", headers={"Authorization": f"Bot {token}"}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def fetch_slash_commands(app_id: str, token: str) -> list[dict]:
    commands = discord_get(f"/applications/{app_id}/commands", token)
    # Leave out right-click (context menu) commands, and fields only Discord uses, such as IDs.
    return [
        {key: command[key] for key in ("name", "description", "type", "options") if command.get(key)}
        for command in sorted(commands, key=lambda c: c["name"])
        if command["type"] == SLASH_COMMAND
    ]


def main() -> None:
    dry_run = "--dry-run" in sys.argv[1:]
    load_env()
    token = require_env("TOKEN")
    dbl_token = None if dry_run else require_env("DISCORDBOTLIST_TOKEN")

    app = discord_get("/applications/@me", token)
    commands = fetch_slash_commands(app["id"], token)
    if not commands:
        sys.exit(f"{app['name']} ({app['id']}) has no slash commands registered")

    if dry_run:
        print(json.dumps(commands, indent=2, ensure_ascii=False))
        print(f"\nWould send {len(commands)} commands for {app['name']} ({app['id']})", file=sys.stderr)
        return

    resp = requests.post(
        f"{DBL_API}/bots/{app['id']}/commands",
        headers={"Authorization": f"Bot {dbl_token}"},
        json=commands,
        timeout=30,
    )
    if not resp.ok:
        sys.exit(f"discordbotlist.com returned {resp.status_code}: {resp.text[:500]}")
    print(f"Sent {len(commands)} commands for {app['name']} ({app['id']})")


if __name__ == "__main__":
    main()
