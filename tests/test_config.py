import pytest

from fixes_finder.config import MissingApiKeyError, Settings, get_api_key


def make_settings(**keys: str | None) -> Settings:
    # _env_file=None: never read the developer's real .env during tests.
    return Settings(_env_file=None, **keys)  # type: ignore[call-arg]


def test_returns_key_when_set() -> None:
    settings = make_settings(gemini_api_key="test-not-a-real-key")
    assert get_api_key(settings, "gemini") == "test-not-a-real-key"


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_key_raises_clear_error(value: str | None) -> None:
    settings = make_settings(gemini_api_key=value)
    with pytest.raises(MissingApiKeyError, match="GEMINI_API_KEY"):
        get_api_key(settings, "gemini")


def test_error_never_contains_other_keys() -> None:
    settings = make_settings(deepseek_api_key="sk-test-value")
    with pytest.raises(MissingApiKeyError) as excinfo:
        get_api_key(settings, "gemini")
    assert "sk-test-value" not in str(excinfo.value)
