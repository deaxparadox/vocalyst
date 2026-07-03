"""Shared pytest fixtures.

Two scopes are provided:

* ``client`` — a FastAPI ``TestClient`` bound to the live ``app`` so
  integration tests exercise the real routing, middleware (rate-limit
  bypassed via env), DB session, and dependencies.
* ``unique_user`` — registers a fresh user/org via the public API and
  returns ``(email, password, access_token, refresh_token, org_id)``.
  Every call mints a brand-new user, so tests stay isolated from one
  another without needing a transactional rollback.

Tests assume Postgres + Redis are already running locally on the ports
configured in ``backend/.env``.

Latency / performance benchmarks register samples into the
:class:`tests._support.benchmark.BenchmarkRecorder`; ``pytest_sessionfinish``
writes ``tests/reports/latency_report.json`` + ``performance_report.html``
whenever the recorder is non-empty.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import Iterator

import pytest


# Disable the rate limiter so the integration tests don't trip the
# per-IP budget shared with the rest of the running app. Must be set
# *before* importing the app so the setting is read at import time.
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")


# Make ``tests/_support`` importable regardless of where pytest is invoked
# from (``pytest tests/unit`` vs. ``pytest tests``).
_HERE = Path(__file__).resolve().parent
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))


@pytest.fixture(scope="session")
def client() -> Iterator:
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def unique_user(client) -> dict:
    """Register + login a fresh user. Returns auth context for the test."""

    suffix = uuid.uuid4().hex[:10]
    email = f"pytest+{suffix}@example.com"
    password = "Test123!Strong"
    org = f"Pytest Org {suffix}"

    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Pytest User",
            "email": email,
            "password": password,
            "organization": org,
        },
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert r.status_code == 200, r.text
    tokens = r.json()

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    ).json()

    return {
        "email": email,
        "password": password,
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
        "organization_id": me["organization"]["id"],
        "user_id": me["id"],
    }


@pytest.fixture
def auth_headers(unique_user):
    return {"Authorization": f"Bearer {unique_user['access_token']}"}


@pytest.fixture(autouse=True)
def _reset_async_rate_limit_client():
    """``common.security.rate_limit`` caches an ``aioredis`` client globally.

    pytest-asyncio spins up a fresh event loop per test, so the cached
    client (bound to a previous loop) raises
    ``RuntimeError: Event loop is closed`` on the next async test that
    touches it. Reset the singleton around every test to keep the suite
    independent of execution order.
    """

    try:
        from common.security import rate_limit

        rate_limit._async_client = None
    except Exception:
        pass
    yield
    try:
        from common.security import rate_limit

        rate_limit._async_client = None
    except Exception:
        pass


@pytest.fixture
def second_user(client) -> dict:
    """A second tenant — used for cross-org isolation tests."""

    suffix = uuid.uuid4().hex[:10]
    email = f"pytest2+{suffix}@example.com"
    password = "Test123!Strong"

    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Pytest User 2",
            "email": email,
            "password": password,
            "organization": f"Pytest Other Org {suffix}",
        },
    )
    tokens = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    ).json()
    return {
        "access_token": tokens["access_token"],
        "headers": {"Authorization": f"Bearer {tokens['access_token']}"},
    }


@pytest.fixture
def existing_user_invited_into_second_org(client, unique_user) -> dict:
    """``unique_user`` (the "victim") already owns org A. A different admin
    invites the victim's existing-account email into a second org (org B),
    promotes them to owner there, and triggers an admin-initiated password
    reset on that membership.

    Used to verify the Stage 1 fix: resetting a member's password must no
    longer hand a usable credential to the requesting admin, must no
    longer touch the victim's password until they actually complete the
    reset via the emailed link, and must no longer silently flip the
    membership to PENDING.

    See docs/INCIDENT_REPORT_2026-07-02.md for the full incident writeup.
    """

    suffix = uuid.uuid4().hex[:10]
    org_b_email = f"pytest-orgb+{suffix}@example.com"
    org_b_password = "Test123!Strong"

    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Org B Owner",
            "email": org_b_email,
            "password": org_b_password,
            "organization": f"Pytest Org B {suffix}",
        },
    )
    org_b_tokens = client.post(
        "/api/v1/auth/login",
        json={"email": org_b_email, "password": org_b_password},
    ).json()
    org_b_headers = {"Authorization": f"Bearer {org_b_tokens['access_token']}"}

    invited = client.post(
        "/api/v1/members",
        json={
            "full_name": "Victim",
            "email": unique_user["email"],
            "role": "admin",
        },
        headers=org_b_headers,
    )
    assert invited.status_code == 201, invited.text
    invited_body = invited.json()
    # Existing account -> created ACTIVE immediately, no acceptance step.
    assert invited_body["member"]["status"] == "active"
    membership_id = invited_body["member"]["membership_id"]

    promoted = client.patch(
        f"/api/v1/members/{membership_id}/role",
        json={"role": "owner"},
        headers=org_b_headers,
    )
    assert promoted.status_code == 200, promoted.text

    reset = client.post(
        f"/api/v1/members/{membership_id}/reset-password",
        headers=org_b_headers,
    )
    assert reset.status_code == 200, reset.text

    return {
        "victim": unique_user,
        "org_b_headers": org_b_headers,
        "org_b_membership_id": membership_id,
        "reset_response": reset.json(),
    }


@pytest.fixture
def dual_org_membership(client) -> dict:
    """Reproduces the residual multi-org ambiguity Stage 1 intentionally
    leaves open (see docs/INCIDENT_REPORT_2026-07-02.md remediation plan).

    A brand-new (never-logged-in) email is invited into TWO independent
    orgs before its first login:

    1. Org A invites it first. Since no ``User`` row exists yet, this
       creates the user AND a PENDING membership, with a temp password
       only the victim receives.
    2. Org B invites the SAME email next. ``MembersService.create`` now
       finds an existing ``User`` row (created by org A's invite) and
       treats the invite as "existing account" -> the org B membership is
       created ACTIVE immediately, even though the victim has never
       actually logged in anywhere and doesn't know org B exists.
    3. When the victim finally logs in with org A's temp password (their
       only known credential), that first login activates org A's
       dormant membership too -- leaving two ACTIVE, equally-ranked
       memberships and an invisible tie-break (most-recently-created
       wins) decides which org they land in.

    Fully closed only once Stage 2 ships explicit, persisted tenant
    selection.
    """

    suffix = uuid.uuid4().hex[:10]
    victim_email = f"pytest-victim+{suffix}@example.com"

    org_a_email = f"pytest-orga+{suffix}@example.com"
    org_a_password = "Test123!Strong"
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Org A Owner",
            "email": org_a_email,
            "password": org_a_password,
            "organization": f"Pytest Org A {suffix}",
        },
    )
    org_a_tokens = client.post(
        "/api/v1/auth/login",
        json={"email": org_a_email, "password": org_a_password},
    ).json()
    org_a_headers = {"Authorization": f"Bearer {org_a_tokens['access_token']}"}
    org_a_id = client.get(
        "/api/v1/auth/me",
        headers=org_a_headers,
    ).json()["organization"]["id"]

    invite_a = client.post(
        "/api/v1/members",
        json={"full_name": "Victim", "email": victim_email, "role": "member"},
        headers=org_a_headers,
    )
    assert invite_a.status_code == 201, invite_a.text
    invite_a_body = invite_a.json()
    assert invite_a_body["member"]["status"] == "pending"
    temp_password_a = invite_a_body["temp_password"]
    assert temp_password_a

    org_b_email = f"pytest-orgb+{suffix}@example.com"
    org_b_password = "Test123!Strong"
    client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Org B Owner",
            "email": org_b_email,
            "password": org_b_password,
            "organization": f"Pytest Org B {suffix}",
        },
    )
    org_b_tokens = client.post(
        "/api/v1/auth/login",
        json={"email": org_b_email, "password": org_b_password},
    ).json()
    org_b_headers = {"Authorization": f"Bearer {org_b_tokens['access_token']}"}

    invite_b = client.post(
        "/api/v1/members",
        json={"full_name": "Victim", "email": victim_email, "role": "member"},
        headers=org_b_headers,
    )
    assert invite_b.status_code == 201, invite_b.text
    # Lands ACTIVE immediately -- the User row already exists (from org
    # A's invite) even though the victim has never logged in anywhere.
    assert invite_b.json()["member"]["status"] == "active"

    return {
        "victim_email": victim_email,
        "temp_password_a": temp_password_a,
        "org_a_id": org_a_id,
    }


# ---------------------------------------------------------------------------
# Benchmark recorder + reporter session hooks
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def recorder():
    """Process-wide latency/perf benchmark recorder."""

    from tests._support.benchmark import get_recorder

    return get_recorder()


def pytest_sessionfinish(session, exitstatus):  # pragma: no cover - hook
    """Persist benchmark samples to ``tests/reports/`` when any were recorded."""

    from tests._support.benchmark import get_recorder
    from tests._support.reporter import (
        build_payload,
        format_console_summary,
        write_reports,
    )

    rec = get_recorder()
    if not rec.samples:
        return

    out = write_reports(rec)
    payload = build_payload(rec)
    summary = format_console_summary(payload)
    try:
        session.config._get_terminal_writer().line(summary)
    except Exception:
        print(summary)
    if out is not None:
        print(
            f"\nReports written to:\n  - {out[0]}\n  - {out[1]}\n"
        )
