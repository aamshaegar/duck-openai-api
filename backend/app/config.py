import os
import secrets
import logging
from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

logger = logging.getLogger("duck_bridge.config")

class Settings(BaseSettings):
    duck_bridge_host: str = Field(default="127.0.0.1", alias="DUCK_BRIDGE_HOST")
    duck_bridge_port: int = Field(default=8787, alias="DUCK_BRIDGE_PORT")

    duck_bridge_api_key: Optional[str] = Field(default=None, alias="DUCK_BRIDGE_API_KEY")
    extension_auth_secret: Optional[str] = Field(default=None, alias="EXTENSION_AUTH_SECRET")

    queue_max_size: int = Field(default=50, alias="QUEUE_MAX_SIZE")
    request_timeout_seconds: float = Field(default=180.0, alias="REQUEST_TIMEOUT_SECONDS")
    min_request_interval_seconds: float = Field(default=2.0, alias="MIN_REQUEST_INTERVAL_SECONDS")

    extension_reconnect_wait_seconds: float = Field(default=10.0, alias="EXTENSION_RECONNECT_WAIT_SECONDS")

    strict_compatibility_mode: bool = Field(default=True, alias="STRICT_COMPATIBILITY_MODE")
    agent_mode: bool = Field(default=False, alias="AGENT_MODE")
    default_model_id: str = Field(default="gpt-6-luna", alias="DEFAULT_MODEL_ID")
    max_prompt_chars: int = Field(default=32000, alias="MAX_PROMPT_CHARS")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

@lru_cache()
def get_settings() -> Settings:
    settings = Settings()

    # Generate secure fallback keys if not explicitly provided
    if not settings.duck_bridge_api_key or settings.duck_bridge_api_key.startswith("sk-duck-bridge-change-me"):
        generated_api_key = f"sk-duck-{secrets.token_hex(16)}"
        settings.duck_bridge_api_key = generated_api_key
        logger.info("Generated ephemeral DUCK_BRIDGE_API_KEY: %s", generated_api_key)

    if not settings.extension_auth_secret or settings.extension_auth_secret.startswith("ext-secret-change-me"):
        generated_ext_secret = f"ext-sec-{secrets.token_hex(16)}"
        settings.extension_auth_secret = generated_ext_secret
        logger.info("Generated ephemeral EXTENSION_AUTH_SECRET: %s", generated_ext_secret)

    if settings.duck_bridge_host not in ("127.0.0.1", "localhost", "::1"):
        logger.warning(
            "SECURITY WARNING: Server is configured to bind to '%s'. "
            "Binding beyond loopback exposes the local bridge to the network!",
            settings.duck_bridge_host
        )

    return settings
