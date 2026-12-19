# Examing — Hybrid Server

FastAPI + SQLAlchemy 2.0 (`NullPool`) + PostgreSQL + Redis backend mirroring the fullstack `/api/v1/*` contract, plus a local PDF prep engine (`PyMuPDF` + Pillow, no network calls).

```bash
cp .env.example .env   # then fill local values
uv sync
uv run python scripts/check_connections.py
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Python 3.12+, managed with `uv`. In production `ENVIRONMENT=production` disables `/docs`, `/redoc` and `/openapi.json`. Never commit `.env`, `local-pdfs/`, uploads, or secrets.

## Seed & admin bootstrap

```bash
# one-time copy of seed data from local fullstack DB into examing_hybrid
SEED_SOURCE_DATABASE_URL="postgresql://examing:...@127.0.0.1:5432/examing_fullstack" uv run python scripts/copy_seed_from_fullstack.py

# create or update a SUPER_ADMIN from env vars
ADMIN_EMAIL="admin@example.local" ADMIN_PASSWORD="change-me-8plus" ADMIN_NAME="Super Admin" uv run python scripts/create_admin.py
```

## Routes

- Public: `GET /api/v1/health`, `GET /api/v1/stats/daily`, `GET /api/v1/institutions`, `GET /api/v1/institutions/{slug}/papers`, `GET /api/v1/papers/{id}`, `POST /api/v1/papers/{id}/start`, `POST /api/v1/papers/{id}/submit`, `GET /api/v1/papers/{id}/practice`, `POST /api/v1/reports`
- Admin: `POST /api/v1/admin/auth/login`, `POST /api/v1/admin/auth/logout`, `GET /api/v1/admin/auth/me`, `GET/POST/PATCH /api/v1/admin/team`, `GET /api/v1/admin/audit-logs`, `GET/POST /api/v1/admin/media`, `GET/POST /api/v1/admin/imports`, `GET /api/v1/admin/papers`, `PATCH /api/v1/admin/papers/{id}/publish`, `PATCH /api/v1/admin/questions/{id}`, `GET /api/v1/admin/reports`, `PATCH /api/v1/admin/reports/{id}`
- Cron (`Authorization: Bearer <CRON_SECRET>` or `x-cron-secret`): `GET /api/v1/cron/cleanup-orphans`, `GET /api/v1/cron/flush-daily-stats`

Uploaded media in local mode is written to `public/uploads/` (gitignored) and served at `/uploads/...`; `CDN_UPLOAD_TOKEN` + `CDN_BASE_URL` switch to CDN upload. Images over 16 million pixels are rejected.

Rate-limit and visitor identity use the TCP peer. `X-Forwarded-For` is trusted only when that peer is loopback (the Next server on this machine, or `verify_wave4.py`). A remote client cannot choose their own key. If Next and this API run on different machines, proxied users share the Next host's address until a proxy secret exists. Unknown admin emails still run Argon2.

## Verification

```bash
set -a; . ./.env; set +a

# 82 live API checks (needs ADMIN_EMAIL + ADMIN_PASSWORD for a temporary @verify.local super admin)
uv run python scripts/verify_wave4.py

# local PDF engine checks (writes gitignored local-pdfs/)
uv run python scripts/verify_pdf_engine.py

# sample PDFs + extraction CLI
uv run python scripts/make_sample_pdfs.py
uv run python scripts/extract_pdf.py local-pdfs/sample-digital-mcq.pdf --out local-pdfs/extracted
```
