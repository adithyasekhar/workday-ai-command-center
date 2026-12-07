"""Governance layer tests: no LLM calls, no network, no Workday tenant.

Covers the three claims in GOVERNANCE.md / config/governance_rules.yaml:
1. AI can only read: blocked and unknown actions are refused, and logged.
2. Sensitive data is masked before it can reach a model.
3. Writes to Workday never execute.
"""

import pytest
import yaml

import src.governance as governance_mod
from src.governance import MASK, RULES_PATH, Governance

with open(RULES_PATH, encoding="utf-8") as f:
    RULES = yaml.safe_load(f)


@pytest.fixture
def gov():
    return Governance()


# ─── 1. Actions ─────────────────────────────────────────────


@pytest.mark.parametrize("action", RULES["blocked_forever"])
def test_every_blocked_action_is_hard_blocked(gov, action):
    result = gov.check_action(action, "test")
    assert result["allowed"] is False
    assert result["action"] == "HARD_BLOCK"


@pytest.mark.parametrize("action", RULES["allowed_actions"])
def test_every_allowed_action_is_permitted(gov, action):
    result = gov.check_action(action, "test")
    assert result["allowed"] is True
    assert result["action"] == "READ_AND_ALERT_ONLY"


@pytest.mark.parametrize("action", ["transfer_funds", "send_offer_letter", "", "READ_INTEGRATION_STATUS"])
def test_unknown_action_is_denied_by_default(gov, action):
    result = gov.check_action(action, "test")
    assert result["allowed"] is False
    assert result["action"] == "DENY_BY_DEFAULT"


def test_blocked_attempt_is_written_to_violation_log(gov):
    gov.check_action("modify_payroll", "test_agent")
    violations = gov.get_violations()
    assert len(violations) == 1
    assert violations[0]["action"] == "modify_payroll"
    assert violations[0]["triggered_by"] == "test_agent"
    assert violations[0]["blocked"] is True


def test_allowed_action_is_written_to_audit_log(gov):
    gov.check_action("read_integration_status", "test_agent")
    events = gov.get_audit_summary()
    assert events[-1]["event_type"] == "ACTION_ALLOWED"
    assert events[-1]["action"] == "read_integration_status"


def test_missing_rules_file_denies_everything(monkeypatch, tmp_path):
    monkeypatch.setattr(governance_mod, "RULES_PATH", str(tmp_path / "missing.yaml"))
    gov = Governance()
    assert gov.check_action("read_integration_status")["allowed"] is False
    assert gov.check_action("modify_payroll")["allowed"] is False


def test_rules_load_regardless_of_working_directory(gov):
    # conftest runs every test from a temp dir, not the repo root
    assert "modify_payroll" in gov.rules["blocked_forever"]


# ─── 2. Masking ─────────────────────────────────────────────


@pytest.mark.parametrize("field", RULES["never_send_to_ai"])
def test_every_never_send_field_is_masked(gov, field):
    assert gov.mask_data({field: "secret-value"})[field] == MASK


@pytest.mark.parametrize("field", [
    "ssn", "SSN", "worker_ssn", "national_id", "bank_account", "tax_id",
    "dob", "base_salary", "hourly_wage", "total_compensation", "health_plan_notes",
])
def test_common_sensitive_variants_are_masked(gov, field):
    assert gov.mask_data({field: "secret-value"})[field] == MASK


@pytest.mark.parametrize("field", [
    "business_process", "missing_manager", "integration_name", "status", "error_message",
])
def test_operational_fields_are_not_masked(gov, field):
    # regression: substring matching on "sin" used to mask these
    assert gov.mask_data({field: "kept"})[field] == "kept"


def test_masked_fields_partial_rules(gov):
    out = gov.mask_data({
        "employee_id": "EMP0012345",
        "email": "jane.doe@example.com",
        "phone": "+1 602 555 0100",
    })
    assert out["employee_id"] == "****2345"
    assert out["email"] == "***@example.com"
    assert out["phone"] == MASK


def test_nested_records_are_masked(gov):
    out = gov.mask_data({
        "integration_name": "Benefits_Feed",
        "worker": {"ssn": "123-45-6789", "name": "Jane"},
        "rows": [{"date_of_birth": "1990-01-01", "status": "ok"}],
    })
    assert out["worker"]["ssn"] == MASK
    assert out["worker"]["name"] == "Jane"
    assert out["rows"][0]["date_of_birth"] == MASK
    assert out["rows"][0]["status"] == "ok"


def test_masking_does_not_mutate_the_input(gov):
    record = {"ssn": "123-45-6789", "nested": {"salary": 100000}}
    gov.mask_data(record)
    assert record == {"ssn": "123-45-6789", "nested": {"salary": 100000}}


def test_workday_client_uses_governance_masking():
    from src.workday_client import WorkdayClient

    out = WorkdayClient()._mask_sensitive_fields(
        {"integration_name": "X", "social_security_number": "1", "employee_id": "EMP9876"}
    )
    assert out == {"integration_name": "X", "social_security_number": MASK, "employee_id": "****9876"}


# ─── 3. Writes never execute ────────────────────────────────


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "post"])
def test_governance_rejects_write_http_methods(gov, method):
    assert gov.validate_http_method(method, "https://tenant/api") is False
    assert gov.get_violations()[-1]["action"] == f"HTTP_{method.upper()}"


def test_governance_accepts_get(gov):
    assert gov.validate_http_method("GET", "https://tenant/api") is True


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_workday_client_write_raises_and_never_sends(monkeypatch, method):
    import src.workday_client as wc

    sent = []
    monkeypatch.setattr(wc.requests, "request", lambda *a, **k: sent.append((a, k)))
    with pytest.raises(PermissionError):
        wc.WorkdayClient()._safe_request(method, "https://tenant/api/workers")
    assert sent == []  # the request never left the process


def test_workday_client_get_is_sent(monkeypatch):
    import src.workday_client as wc

    sent = []
    monkeypatch.setattr(wc.requests, "request", lambda *a, **k: sent.append(a) or "response")
    assert wc.WorkdayClient()._safe_request("get", "https://tenant/api") == "response"
    assert sent == [("GET", "https://tenant/api")]
