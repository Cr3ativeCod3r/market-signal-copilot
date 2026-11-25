import pytest
from pydantic import ValidationError

from copilot.infra.settings import Settings


def test_reads_prefixed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COPILOT_ENV", "test")
    monkeypatch.setenv("COPILOT_TIINGO_API_KEY", "secret-123")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.env == "test"
    assert settings.tiingo_api_key is not None
    assert settings.tiingo_api_key.get_secret_value() == "secret-123"


def test_secrets_are_masked_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COPILOT_TIINGO_API_KEY", "secret-123")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert "secret-123" not in repr(settings)


def test_invalid_value_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COPILOT_DATABASE_URL", "not-a-dsn")

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)  # type: ignore[call-arg]
