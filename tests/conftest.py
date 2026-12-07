import pytest


@pytest.fixture(autouse=True)
def _isolated_cwd(tmp_path, monkeypatch):
    """Governance writes logs/ relative to the working directory: keep every
    test's audit and violation logs in its own temp dir, never in the repo."""
    monkeypatch.chdir(tmp_path)
    for var in ("WORKDAY_TOKEN_URL", "WORKDAY_CLIENT_ID", "WORKDAY_CLIENT_SECRET",
                "WORKDAY_REFRESH_TOKEN", "WORKDAY_REPORT_URL", "WORKDAY_BASE_URL",
                "OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    yield
