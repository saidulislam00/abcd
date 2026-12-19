"""Settings from environment variables (Railway, or `--env-file .env` locally)."""

import os


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. See .env.example.")
    return value


class Settings:
    # Read on use, not at import, so tests and /health work without Supabase keys.
    def supabase_url(self) -> str:
        return _required("SUPABASE_URL")

    def supabase_service_role_key(self) -> str:
        return _required("SUPABASE_SERVICE_ROLE_KEY")

    def supabase_anon_key(self) -> str:
        return _required("SUPABASE_ANON_KEY")

    def cors_origins(self) -> list[str]:
        raw = os.getenv("CORS_ORIGINS", "http://localhost:3000")
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


settings = Settings()
