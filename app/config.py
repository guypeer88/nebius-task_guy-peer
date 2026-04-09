from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    nebius_api_key: str = ""
    nebius_base_url: str = "https://api.studio.nebius.com/v1/"
    nebius_model: str = "meta-llama/Llama-3.3-70B-Instruct-fast"
    request_timeout_seconds: float = 20.0
    github_timeout_seconds: float = 20.0
    max_selected_files: int = 50
    per_file_excerpt_chars: int = 3000
    max_total_context_chars: int = 80000
    max_file_size_bytes: int = 200_000

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls()
