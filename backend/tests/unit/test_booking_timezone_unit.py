"""Unit tests for booking timezone resolution (Increment 2, spec §3.4).

Policy (decided): lead_tz -> campaign_tz -> business default. NEVER a silent UTC.
The resolver signals when it fell through to the default so the caller can log
loudly and have the agent verbally confirm the timezone before booking (rule 5).
"""

from modules.ai.booking_tools import resolve_booking_timezone


def test_lead_timezone_wins_when_present():
    tz, used_default = resolve_booking_timezone(
        lead_tz="America/New_York",
        campaign_tz="Asia/Kolkata",
        default_tz="Europe/London",
    )
    assert tz == "America/New_York"
    assert used_default is False


def test_falls_back_to_campaign_when_lead_absent():
    tz, used_default = resolve_booking_timezone(
        lead_tz="",
        campaign_tz="Asia/Kolkata",
        default_tz="Europe/London",
    )
    assert tz == "Asia/Kolkata"
    assert used_default is False


def test_falls_back_to_business_default_when_both_absent():
    tz, used_default = resolve_booking_timezone(
        lead_tz=None,
        campaign_tz=None,
        default_tz="Asia/Kolkata",
    )
    assert tz == "Asia/Kolkata"
    assert used_default is True


def test_invalid_lead_timezone_is_skipped_then_default_used():
    tz, used_default = resolve_booking_timezone(
        lead_tz="Mars/Phobos",
        campaign_tz=None,
        default_tz="Asia/Kolkata",
    )
    assert tz == "Asia/Kolkata"
    assert used_default is True


def test_never_returns_utc_silently_when_no_inputs():
    # The whole point: there is no implicit UTC. With no usable input and the
    # business default supplied, we get the default flagged as a fallback.
    tz, used_default = resolve_booking_timezone(
        lead_tz="", campaign_tz="", default_tz="Asia/Kolkata"
    )
    assert tz != "UTC"
    assert used_default is True
