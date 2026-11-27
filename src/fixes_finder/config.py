"""Secret settings, loaded from environment variables or a local .env file.

Non-secret settings (models, rate limits, paths) live in config.toml.
"""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

Provider = Literal["gemini", "deepseek", "anthropic"]


class Settings(BaseSettings):
    """Reads GEMINI_API_KEY etc. Env var names match field names, case-insensitively."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    llm_provider: Provider = "gemini"
    gemini_api_key: SecretStr | None = None
    deepseek_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None


class MissingApiKeyError(RuntimeError):
    """Raised when the selected provider's API key is not configured."""


def env_var_name(provider: Provider) -> str:
    """'gemini' -> 'GEMINI_API_KEY'."""
    return f"{provider.upper()}_API_KEY"


def get_api_key(settings: Settings, provider: Provider) -> str:
    """Return the API key for `provider` as a plain string.

    Raises MissingApiKeyError if the key is unset or blank. The message names
    the env var to set and never contains a key value.
    """
    secrets: dict[Provider, SecretStr | None] = {
        "gemini": settings.gemini_api_key,
        "deepseek": settings.deepseek_api_key,
        "anthropic": settings.anthropic_api_key,
    }
    secret = secrets[provider]
    # `GEMINI_API_KEY=` in .env gives an empty string, not None: treat both as missing.
    if secret is None or not secret.get_secret_value().strip():
        name = env_var_name(provider)
        raise MissingApiKeyError(
            f"{name} is not set. Copy .env.example to .env and paste your key after '{name}='."
        )
    return secret.get_secret_value()
