from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ELIO_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr = SecretStr("")
    release_sha: str = Field(default="local", pattern=r"^(local|[0-9a-f]{40})$")
    db_connect_timeout_seconds: int = Field(default=2, ge=1, le=30)
    db_query_timeout_seconds: int = Field(default=5, ge=1, le=60)
    pdf_provider: Literal["off", "fake", "gemini"] = "off"
    gemini_model: str = Field(default="gemini-3.1-flash-lite", pattern=r"^[a-zA-Z0-9._-]+$")
    gemini_api_key: SecretStr = SecretStr("")
    private_files_dir: Path = Path("./data/private")

    self_registration_enabled: bool = False

    # Sessions: opaque cookie, absolute lifetime, no sliding renewal.
    session_cookie_name: str = "elio_session"
    session_ttl_hours: int = Field(default=12, ge=1, le=24 * 14)
    # Browsers accept Secure cookies on http://localhost; set False only for plain-HTTP test clients.
    session_cookie_secure: bool = True

    # Store temporary passwords in private files for operator delivery.
    credential_outbox_dir: Path = Path("./data/private/credential-outbox")

    @model_validator(mode="after")
    def validate_production(self):
        if self.environment == "production":
            if not self.session_cookie_secure:
                raise ValueError("Production requires secure session cookies.")
            if self.self_registration_enabled:
                raise ValueError("Production requires self-registration to be disabled.")
            if not self.database_url.get_secret_value().strip():
                raise ValueError("Production requires a database URL.")
        return self
