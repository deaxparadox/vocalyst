"""Regression tests for the 2026-07-02 multi-org tenant-resolution incident.

See docs/INCIDENT_REPORT_2026-07-02.md for the full writeup and remediation
plan. Stage 0 of that plan wrote these tests FIRST, against pre-fix code, to
characterize the actual bugs before any fix landed. As Stage 1 shipped, the
account-takeover and shared-password tests below were inverted into
assertions of the correct, fixed behavior. The remaining
`test_dual_org_membership_*` tests characterize the residual gap Stage 1
intentionally leaves open, to be closed by Stage 2 (explicit, persisted
tenant selection).
"""

from __future__ import annotations

import uuid

import pytest


pytestmark = pytest.mark.api


# ---------------------------------------------------------------------------
# Stage 1: account-takeover vector via admin-triggered password reset.
# ---------------------------------------------------------------------------


def test_reset_password_no_longer_returns_a_credential(
    existing_user_invited_into_second_org,
):
    """Fixed behavior: the endpoint never hands back a usable password.

    Before the fix, `POST /members/{id}/reset-password` returned a
    plaintext `temp_password` directly to the requesting admin — letting
    any admin of ANY org a user belongs to log in as that user everywhere,
    not just in the admin's own org.
    """
    reset_response = existing_user_invited_into_second_org["reset_response"]
    assert "temp_password" not in reset_response
    assert reset_response["message"]


def test_org_b_admin_reset_no_longer_breaks_org_a_login(
    client, existing_user_invited_into_second_org
):
    """Fixed behavior: an admin-triggered reset in org B must not touch
    the victim's actual password at all until the victim completes the
    reset via their emailed link — so their original org-A password
    keeps working right after org B's admin triggers the reset.
    """
    victim = existing_user_invited_into_second_org["victim"]

    login_with_original_password = client.post(
        "/api/v1/auth/login",
        json={"email": victim["email"], "password": victim["password"]},
    )
    assert login_with_original_password.status_code == 200, (
        login_with_original_password.text
    )


def test_admin_triggered_reset_does_not_change_membership_status(
    client, existing_user_invited_into_second_org
):
    """Fixed behavior: resetting a member's password must not mutate
    their membership status as a side effect — status has no functional
    purpose here and mutating it was the mechanism that put a membership
    to sleep for 3 weeks in the original incident.
    """
    org_b_headers = existing_user_invited_into_second_org["org_b_headers"]
    membership_id = existing_user_invited_into_second_org["org_b_membership_id"]

    members = client.get("/api/v1/members", headers=org_b_headers).json()
    target = next(m for m in members if m["membership_id"] == membership_id)
    assert target["status"] == "active"


# ---------------------------------------------------------------------------
# Residual gap (documented, deferred to Stage 2): two orgs inviting the
# same not-yet-activated email still produce an invisible tie.
# ---------------------------------------------------------------------------


def test_first_login_activates_dormant_membership(client, dual_org_membership):
    """Sanity check: a genuine first-ever login still activates a
    brand-new invite's dormant PENDING membership — confirms the Stage 1
    `last_login_at` gate doesn't break the legitimate new-user activation
    path (it must still fire the first time, just not on every later
    login for unrelated orgs).
    """
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": dual_org_membership["victim_email"],
            "password": dual_org_membership["temp_password_a"],
        },
    )
    assert login.status_code == 200, login.text


def test_dual_org_membership_still_resolves_ambiguously_today(
    client, dual_org_membership
):
    """Characterization test for the RESIDUAL gap Stage 1 intentionally
    leaves open: two orgs inviting the same not-yet-activated email still
    produces an invisible tie, resolved by `created_at DESC`, with zero
    signal to the user.

    Stage 2 fix: once "current organization" is pinned at login instead
    of re-derived per request, this must be replaced by an assertion that
    the victim's session lands on a specific, explicit, auditable choice
    — never a silent tie-break.
    """
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": dual_org_membership["victim_email"],
            "password": dual_org_membership["temp_password_a"],
        },
    )
    assert login.status_code == 200, login.text
    access_token = login.json()["access_token"]

    me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me.status_code == 200, me.text
    resolved_org_id = me.json()["organization"]["id"]

    # BUG (residual, deferred to Stage 2): resolves to org B (created
    # after org A), not org A — where the victim's invite, and their
    # only known credential, actually came from.
    assert resolved_org_id != dual_org_membership["org_a_id"], (
        "expected today's ranking heuristic to (incorrectly) resolve the "
        "victim into org B instead of their real org A — if this now "
        "fails, Stage 2 may already be shipped; update this test per the "
        "docstring instructions above"
    )


# ---------------------------------------------------------------------------
# Stage 2: explicit, persisted tenant selection.
# ---------------------------------------------------------------------------


def test_select_organization_switches_pinned_org_and_persists_for_next_login(
    client, unique_user
):
    """The only supported way to move between orgs is an explicit,
    audited switch — and once made, that choice persists as the default
    for the user's NEXT login too (via users.last_organization_id),
    rather than being re-derived by the ranking heuristic every time.
    """
    org_a_id = unique_user["organization_id"]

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
            "role": "member",
        },
        headers=org_b_headers,
    )
    assert invited.status_code == 201, invited.text
    org_b_id = client.get(
        "/api/v1/auth/me", headers=org_b_headers
    ).json()["organization"]["id"]

    # Starts pinned to org A (from the unique_user fixture's own login).
    victim_headers = {"Authorization": f"Bearer {unique_user['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=victim_headers)
    assert me.json()["organization"]["id"] == org_a_id

    switched = client.post(
        "/api/v1/auth/select-organization",
        json={
            "organization_id": org_b_id,
            "refresh_token": unique_user["refresh_token"],
        },
        headers=victim_headers,
    )
    assert switched.status_code == 200, switched.text
    new_tokens = switched.json()

    me_after_switch = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert me_after_switch.json()["organization"]["id"] == org_b_id

    # A brand-new login (fresh session, no explicit selection this time)
    # now defaults to org B too — the last EXPLICIT choice — not
    # whatever the ranking heuristic would otherwise pick.
    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": unique_user["email"], "password": unique_user["password"]},
    )
    assert relogin.status_code == 200, relogin.text
    relogin_me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {relogin.json()['access_token']}"},
    )
    assert relogin_me.json()["organization"]["id"] == org_b_id


def test_select_organization_rejects_non_member_org(
    client, unique_user, second_user
):
    other_org_id = client.get(
        "/api/v1/auth/me", headers=second_user["headers"]
    ).json()["organization"]["id"]

    resp = client.post(
        "/api/v1/auth/select-organization",
        json={
            "organization_id": other_org_id,
            "refresh_token": unique_user["refresh_token"],
        },
        headers={"Authorization": f"Bearer {unique_user['access_token']}"},
    )
    assert resp.status_code == 403


def test_refresh_token_rejected_as_bearer_access_token(client, unique_user):
    """Access and refresh tokens are signed with the same secret/algorithm,
    so without an explicit type check a leaked refresh token could be
    replayed as a bearer credential. Confirms common.security.dependencies
    .get_current_user rejects it.
    """
    resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {unique_user['refresh_token']}"},
    )
    assert resp.status_code == 401
