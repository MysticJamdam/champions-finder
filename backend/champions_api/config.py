from __future__ import annotations

import pathlib

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHARED_DATA = REPO_ROOT / "shared" / "data"


class Settings(BaseSettings):
    # Only .env, never .env.example. Falling back to the example file meant a
    # host with DATABASE_URL unset would quietly try localhost and fail with a
    # connection error instead of saying the variable is missing.
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://champions:champions@localhost:5433/champions"
    #: Set on platforms that freeze the process between requests, so the engine
    #: keeps no connection pool of its own.
    serverless: bool = False
    active_format: str = "reg-mb"
    cors_origins: str = "http://localhost:5173"
    # Served from the frontend's own origin by default. Hotlinking the upstream
    # sprite repo cost an extra DNS + TLS handshake and ~52 ms per sprite across
    # the ~150 a results page renders. Populate with:
    #   python scraper/tools/fetch_sprites.py
    sprite_base_url: str = "/sprites"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def pokedex_path(self) -> pathlib.Path:
        return SHARED_DATA / "pokedex.json"

    def format_path(self, key: str) -> pathlib.Path:
        return SHARED_DATA / "formats" / f"{key}.json"


settings = Settings()
