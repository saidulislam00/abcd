# Matrikontho API (FastAPI)

```
uv sync                       # add --extra whisper for local speech-to-text
cp .env.example .env          # fill in the keys
uv run uvicorn app.main:app --reload --env-file .env
uv run pytest
```

- Database: run `supabase/migrations/*.sql` on the Supabase project once.
- Railway: deploys from `Dockerfile` with this folder as the root directory; set the variables from `.env.example`.
- New health workers log in only after `approved = true` is set on their row in `profiles`.
- Live access-rule tests (real Supabase project, creates and deletes throwaway accounts):
  `set -a; . ./.env; set +a; MATRIKONTHO_LIVE_TESTS=1 uv run pytest tests/test_live_rls.py -v`
- Logs: one line per request with `rid=<id>`; the same ID is in the `X-Request-ID` response header.
