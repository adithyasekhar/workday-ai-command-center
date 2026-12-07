"""--demo must work on a clean clone: no tenant, no API keys, no network."""

import pytest
import requests

from src.tools.health_report import get_tenant_health_report


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("demo mode tried to make an HTTP request")

    for name in ("request", "get", "post", "put", "patch", "delete"):
        monkeypatch.setattr(requests, name, refuse)


def test_demo_report_runs_offline_on_bundled_data(no_network, monkeypatch):
    # credentials present in the environment must still be ignored in demo mode
    monkeypatch.setenv("WORKDAY_TOKEN_URL", "https://tenant.example/token")
    monkeypatch.setenv("WORKDAY_CLIENT_ID", "x")
    monkeypatch.setenv("WORKDAY_CLIENT_SECRET", "x")
    monkeypatch.setenv("WORKDAY_REFRESH_TOKEN", "x")

    report = get_tenant_health_report(demo=True)

    assert "OVERALL STATUS : 🔴 CRITICAL" in report
    assert "Total Issues : 4" in report
    assert "Benefits_Feed_ADP — Failed: SFTP connection refused" in report
    assert "alerted" not in report  # the report must not claim a notification it never sent
