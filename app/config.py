from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET_KEY = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    product_name: str = "Answershed"
    environment: Literal["dev", "prod"] = "dev"
    database_url: str = "postgresql://app:app@localhost:5432/app"
    redis_url: str = "redis://localhost:6379/0"

    engine_mode: Literal["live", "replay"] = "replay"
    anthropic_api_key: str | None = None
    engine_model: str = "claude-haiku-5-5"
    extract_model: str = "claude-haiku-5-5"
    search_tool_version: str = "web_search_20260318"
    max_uses: int = 5
    max_tokens: int = 4096
    max_concurrency: int = 12
    runs_per_minute: int = 60
    max_daily_usd: float = 40.0
    max_experiment_usd: float = 40.0  # un Experiment de 10 fuentes con 200/100 estima ~31.4 USD (medido: 28.96)
    replay_path: str = "data/replay/demo.jsonl"
    domain_pool_path: str = "data/domain_pool.txt"  # reserva de placebos si el pool de la base no alcanza

    admin_password: str | None = None
    secret_key: str = DEFAULT_SECRET_KEY
    contact_email: str = ""
    # Firma los retos de ALTCHA del tablero de feedback. Vacía: se deriva de secret_key (app.web.altcha.altcha_key).
    altcha_hmac_key: str = ""

    # El tamaño que se vende (13 dic): 200 corridas de B0 y 100 por brazo, para intervalos de unos ±12 puntos.
    n_b0: int = 200
    n_sb: int = 20
    n_arm: int = 100

    @model_validator(mode="after")
    def _require_real_secrets_in_prod(self) -> "Settings":
        if self.environment == "prod":
            if len(self.secret_key) < 32 or self.secret_key == DEFAULT_SECRET_KEY:
                raise ValueError("secret_key must be at least 32 characters and not the default in prod")
            if not self.admin_password:
                raise ValueError("admin_password is required in prod")
            if not self.contact_email.strip():
                raise ValueError("contact_email is required in prod (the privacy notice names it as the contact)")
            # Con una llave corta, quien la adivine firma sus propios retos y el captcha deja de servir.
            if self.altcha_hmac_key and len(self.altcha_hmac_key) < 32:
                raise ValueError("altcha_hmac_key must be empty (derived from secret_key) or at least 32 characters "
                                 "in prod")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
