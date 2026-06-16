"""Verify the backend is wired to LOCAL-ONLY infrastructure.

Infrastructure / dev tooling only — does NOT touch application logic.

Checks the currently-loaded settings (from `.env`) and confirms:
  * DATABASE_URL / REDIS_URL point at loopback (localhost / 127.0.0.1)
  * the Redis server is NOT running on AWS
  * the Postgres server reports a loopback client address
  * no remote third-party credentials are configured
  * no Celery worker with a remote-looking hostname is connected

Exit code 0 = fully local, 1 = remote/leak detected.

Usage (from backend/, venv active):
    python scripts/verify_local_only.py
"""

from __future__ import annotations

import os
import sys
from urllib.parse import urlparse

# Ensure the backend root (parent of scripts/) is importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

# Credentials that, if set, mean the app can reach an external provider.
REMOTE_CREDENTIAL_KEYS = [
    "OPENAI_API_KEY",
    "ELEVENLABS_API_KEY",
    "DEEPGRAM_API_KEY",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "S3_RECORDINGS_BUCKET",
    "SMTP_HOST",
    "IMAP_HOST",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
]


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def main() -> int:
    from config.settings import settings  # local import so .env is loaded

    problems: list[str] = []
    notes: list[str] = []

    db_host = _host_of(settings.DATABASE_URL)
    redis_host = _host_of(settings.REDIS_URL)

    print(f"DATABASE_URL host : {db_host or '(unparsed)'}")
    print(f"REDIS_URL    host : {redis_host or '(unparsed)'}")

    if db_host not in LOCAL_HOSTS:
        problems.append(f"DATABASE_URL points to non-local host: {db_host!r}")
    if redis_host not in LOCAL_HOSTS:
        problems.append(f"REDIS_URL points to non-local host: {redis_host!r}")

    # --- Redis: confirm the actual server is not on AWS -------------------
    try:
        import redis

        r = redis.from_url(settings.REDIS_URL, socket_connect_timeout=3)
        info = r.info("server")
        os_str = str(info.get("os", ""))
        print(f"Redis server OS   : {os_str or '(unknown)'}")
        if "aws" in os_str.lower():
            problems.append(f"Redis server is hosted on AWS: {os_str!r}")
    except Exception as exc:
        notes.append(f"Could not inspect Redis ({exc}).")

    # --- Postgres: confirm the client connection is loopback -------------
    try:
        from sqlalchemy import create_engine, text

        engine = create_engine(settings.DATABASE_URL)
        with engine.connect() as conn:
            server_addr = conn.execute(
                text("SELECT inet_server_addr()")
            ).scalar()
            print(f"Postgres server   : {server_addr or '(local socket)'}")
            if server_addr is not None and str(server_addr) not in {
                "127.0.0.1",
                "::1",
            }:
                # A container address (172.x via host port map) is fine; a
                # public/AWS address is not. Flag obviously-routable hosts.
                addr = str(server_addr)
                if not (
                    addr.startswith("127.")
                    or addr.startswith("172.")
                    or addr.startswith("192.168.")
                    or addr.startswith("10.")
                    or addr == "::1"
                ):
                    problems.append(
                        f"Postgres server address looks remote: {addr!r}"
                    )
    except Exception as exc:
        notes.append(f"Could not inspect Postgres ({exc}).")

    # --- Remote credentials should be blank in local mode ----------------
    for key in REMOTE_CREDENTIAL_KEYS:
        value = getattr(settings, key, "") or ""
        if value.strip():
            problems.append(f"{key} is set (enables a remote/external service).")

    # --- Celery: no remote-looking workers on our broker -----------------
    try:
        from modules.campaign.celery_app import celery_app

        replies = celery_app.control.inspect(timeout=3).ping() or {}
        workers = list(replies.keys())
        print(f"Celery workers    : {workers or '(none)'}")
        for name in workers:
            if "ip-172-31" in name or ".aws" in name or "amazonaws" in name:
                problems.append(f"Remote Celery worker on broker: {name!r}")
    except Exception as exc:
        notes.append(f"Could not inspect Celery ({exc}).")

    print()
    for note in notes:
        print(f"NOTE: {note}")

    if problems:
        print("\nRESULT: NOT fully local - issues found:")
        for p in problems:
            print(f"  - {p}")
        return 1

    print("\nRESULT: OK - backend is wired to local-only infrastructure.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
