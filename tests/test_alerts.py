"""Alert de-duplication and Teams Adaptive Cards (ported from Workday-Monitor).

No network: requests.post in the notifier is replaced by a recorder.
"""

import pytest

import src.notifier as notifier_mod
from src.alert_dedupe import AlertDeduper
from src.tools.integration_tool import check_integration_failures

CHANNEL_VARS = ("SLACK_WEBHOOK_URL", "TEAMS_WEBHOOK_URL", "EMAIL_SMTP_HOST",
                "OUTLOOK_USERNAME", "ZOOM_WEBHOOK_URL")


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code
        self.text = ""


@pytest.fixture
def teams(monkeypatch):
    """Only Teams configured; every POST is recorded and answered with .status."""
    for var in CHANNEL_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("TEAMS_WEBHOOK_URL", "https://example.webhook.office.com/workflows/abc")

    class Recorder:
        status = 202  # what Teams Workflows webhooks return
        posts = []

    def fake_post(url, json=None, **kwargs):
        Recorder.posts.append(json)
        return FakeResponse(Recorder.status)

    monkeypatch.setattr(notifier_mod.requests, "post", fake_post)
    return Recorder


def _is_adaptive_card(payload):
    att = payload["attachments"][0]
    return (payload["type"] == "message"
            and att["contentType"] == "application/vnd.microsoft.card.adaptive"
            and att["content"]["type"] == "AdaptiveCard")


def test_one_failure_produces_one_card_across_repeated_checks(teams):
    # Worksheet 2 checkpoint: a simulated failure produces ONE deduped Teams card.
    first = check_integration_failures("Benefits_Feed_ADP")
    second = check_integration_failures("Benefits_Feed_ADP")
    third = check_integration_failures("Benefits_Feed_ADP")

    assert len(teams.posts) == 1
    assert _is_adaptive_card(teams.posts[0])
    assert "Notified: ['teams']" in first
    assert "deduplicated" in second and "deduplicated" in third
    # the failure is still reported to the user every time; only the alert is suppressed
    assert "Benefits_Feed_ADP — Failed" in third


def test_card_content(teams):
    check_integration_failures("Benefits_Feed_ADP")
    body = teams.posts[0]["attachments"][0]["content"]["body"]
    facts = {f["title"]: f["value"] for f in body[2]["facts"]}
    assert facts["System"] == "INTEGRATION — Benefits_Feed_ADP"
    assert facts["Error"].startswith("SFTP connection refused")
    assert any("AI is read-only" in b.get("text", "") for b in body)


def test_failed_delivery_is_retried_next_check(teams):
    teams.status = 500
    out = check_integration_failures("Benefits_Feed_ADP")
    assert "Notified: []" in out
    teams.status = 202
    out = check_integration_failures("Benefits_Feed_ADP")
    assert "Notified: ['teams']" in out  # not marked as alerted after the failed send
    assert len(teams.posts) == 2


def test_202_accepted_counts_as_sent_and_200_still_works(teams):
    router = notifier_mod.NotificationRouter()
    assert router._send_teams_clear("now") is True
    teams.status = 200
    assert router._send_teams_clear("now") is True
    teams.status = 400
    assert router._send_teams_clear("now") is False
    assert all(_is_adaptive_card(p) for p in teams.posts)


def test_dedupe_survives_restart():
    AlertDeduper().mark_alerted({"integration_name": "X", "initiated_on": "2026-05-24T02:13:00"})
    assert AlertDeduper().already_alerted({"integration_name": "X", "initiated_on": "2026-05-24T02:13:00"})


def test_new_run_of_same_integration_alerts_again():
    d = AlertDeduper()
    d.mark_alerted({"integration_name": "X", "initiated_on": "2026-05-24T02:13:00"})
    assert not d.already_alerted({"integration_name": "X", "initiated_on": "2026-05-25T02:13:00"})
    assert not d.already_alerted({"integration_name": "Y", "initiated_on": "2026-05-24T02:13:00"})
