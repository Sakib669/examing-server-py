# Wave 4 Hybrid App Mirror Spec

**Status:** Accepted (follows the approved master plan)
**Date:** 2026-12-19
**Scope:** `hybrid-app/server/` (FastAPI mirror) and `hybrid-app/client/` (Next.js mirror).

## Summary

Build the Python backend and its Next.js frontend mirror. Both speak the exact same REST `/api/v1/*` contract and use the same PostgreSQL tables as `fullstack-app`. Add a local PDF prep engine tested on sample PDFs in gitignored `local-pdfs/`.

## Server decisions

- **Stack:** FastAPI + SQLAlchemy 2.0 async + asyncpg with `NullPool` (existing `app/db/engine.py`) + Alembic + pydantic-settings + redis asyncio client. New packages: `alembic`, `argon2-cffi`, `pillow`, `pymupdf`, `python-multipart`.
- **Models:** `app/models/` holds one SQLAlchemy model per Prisma model (18 tables). Enum type names, table names, column names, constraints and indexes match the Prisma migration 1:1 so either backend can read the same database.
- **Migrations:** Alembic at `alembic/` with `alembic.ini`; `env.py` reads `DATABASE_URL` (direct, unpooled) and converts it to an asyncpg URL. One baseline migration creates all tables, enums and indexes. `alembic upgrade head` targets local `examing_hybrid`.
- **Seed for local tests:** `scripts/copy_seed_from_fullstack.py` copies all rows from a source fullstack database into the hybrid database and resets sequences. Source URL comes from `--source-url` or `SEED_SOURCE_DATABASE_URL` (never committed). This keeps one source of truth for sample content.
- **Errors:** `ApiError(status, code, message, headers)` plus one exception handler returns `{"error": {"code", "message"}}`. Pydantic validation failures and invalid JSON return status 400 with code `VALIDATION_ERROR` or `INVALID_JSON`, matching the Next.js routes.
- **Auth tokens:** The admin cookie `examing_admin` and exam tokens use the same format as fullstack: base64url JSON + `.` + HMAC-SHA256 base64url signature. Same secrets make tokens interchangeable across both stacks. Admin cookie is `HttpOnly; SameSite=Strict; Path=/`, `Secure` in production, 8 hour TTL. Every admin request re-reads the admin row and checks `is_suspended` and `session_version`.
- **Passwords:** Argon2id via `argon2-cffi`; verifies existing hashes created by `@node-rs/argon2`.
- **Redis:** `app/core/redis.py` exposes `get`, `set` (with `ex`, `exat`, `nx`), `del`, `incr`, `expire`, `pfadd`, `pfcount`, `ping`. Local `redis.asyncio` in development; Upstash REST through stdlib HTTP in production. Key names, TTLs and rate limits match fullstack exactly (`examing:used:*`, `examing:rl:*`, `examing:uv:*`, `examing:exams:*`, `examing:keys:*`, `examing:admin:auth:*`).
- **Grading parity:** Integer thousandths math, section and paper answer caps, `ignored` status without penalty, candidate penalty after raw score, percentage rounding, replay lock, expiry check, served question check and option key check all mirror `fullstack-app/src/services/exam.ts`.
- **Services:** `app/services/` holds `stats.py`, `institutions.py`, `exam.py`, `admin.py`, `media.py`, `imports.py`, `reports.py`. Routes in `app/api/v1/` stay thin and only validate input, rate limit, call a service and shape the response.
- **Rate limits (per IP, 10 minute or hourly window):** start 30/10min, submit 30/10min, practice 60/10min, reports 5/hour, admin login 10/10min. Exceeded returns 429 `RATE_LIMITED` with `Retry-After`.
- **Media:** multipart `file` up to 5 MB; png, jpeg, webp, gif only. Pillow applies EXIF rotation, resizes to fit 1400 px, encodes WebP quality 78. SHA-256 dedupe; duplicate non purged asset is returned. With `CDN_UPLOAD_TOKEN` + `CDN_BASE_URL` the bytes go by HTTP PUT, otherwise to `public/uploads/{sha}.webp` served at `/uploads/{sha}.webp` through a FastAPI static mount. Unreadable image returns 400 `INVALID_IMAGE`. Cleanup cron purges PENDING assets older than 24 hours and removes local files.
- **Imports:** `POST /api/v1/admin/imports` with `idempotencyKey`. Completed batch replays 200 `{replayed: true}`. A failed batch retries with the same key, increments `retryCount`. One database transaction creates DRAFT paper, groups, sections, questions, solutions, attached media and the COMPLETED batch row. Any failure rolls back and marks the batch FAILED outside the transaction.
- **Cron:** `GET /api/v1/cron/cleanup-orphans` and `GET /api/v1/cron/flush-daily-stats` require `Authorization: Bearer CRON_SECRET` or `x-cron-secret`, compared in constant time.
- **Admin bootstrap:** `scripts/create_admin.py` upserts a SUPER_ADMIN from `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME`.
- **Security:** FastAPI static files for `/uploads`, CORS from `ALLOWED_ORIGINS` (already present), `Cache-Control` headers mirroring the Next.js routes.

## PDF engine decisions

- `app/pdf_engine/extract.py` uses PyMuPDF for page text and embedded images, Pillow for WebP compression.
- Functions: `inspect_pdf(path)` returns page count, file size, per page text length and whether a page looks scanned (no extractable text); `render_page_webp(path, page_index, out_path, max_width=1400)` renders a page to WebP and reports bytes; `extract_questions(path)` parses numbered MCQs with `ক) খ) গ) ঘ)` or `A) B) C) D)` options and returns draft question objects plus warnings; `extract_figures(path, out_dir)` writes embedded and page images as WebP files.
- CLI `scripts/extract_pdf.py <pdf> [--out dir]` prints a JSON draft in the import payload shape with placeholder institution/paper fields so an admin can fill and send to `/api/v1/admin/imports`. All uploads stay local; nothing leaves the machine.
- Sample PDFs are generated into gitignored `local-pdfs/` by `scripts/make_sample_pdfs.py`: one digital text MCQ sheet with an embedded figure, one image-only scanned sheet. No sample PDFs are committed.
- Gemini Flash OCR is an optional offline extra for later; Wave 4 does not call any external AI service.

## Client mirror decisions

- Copy the fullstack frontend pages, components, styles, fonts, theme, CSP proxy (`src/proxy.ts`) and `icon.svg` into `hybrid-app/client`, on port 3001.
- Server pages call FastAPI through `src/lib/api-server.ts` using `env.API_BASE_URL` (server only). Client components keep relative `/api/v1/*` fetches.
- `src/app/api/v1/[...path]/route.ts` proxies every method to `${API_BASE_URL}/api/v1/...`, forwards cookies, `user-agent`, `x-forwarded-for`, `x-real-ip`, content type and body, and passes back status, JSON and all `Set-Cookie` headers.
- `src/app/uploads/[...path]/route.ts` proxies local media from FastAPI `/uploads/...`.
- Shared view types live in `src/lib/api-types.ts` instead of importing server services.
- `next.config.ts` keeps the existing hardening. `package.json` adds only the UI dependencies the mirror needs.

## Requirements checklist

- All public, admin and cron routes exist at the same paths and methods with matching JSON shapes as fullstack.
- `scripts/verify_wave4.py` runs live checks against the FastAPI server: health, institutions, timeline, daily stats, paper meta, start/submit grading for sample papers (including penalty, cap, replay), practice paging, reports, admin login, RBAC, team update revocation, question edit revision, publish, import fail/retry/replay, media upload dedupe, cron auth and cleanup, audit logs.
- `scripts/verify_pdf_engine.py` runs the engine on the two generated sample PDFs.
- Client: `bun run typecheck`, `bun run build`, and a browser pass against the production client and FastAPI showing home, timeline, exam flow, practice flow, admin flow, dark mode and 390 px mobile with no overflow.

## Non goals

- No GraphQL, Kafka, BullMQ, MongoDB or paid services.
- No live AI OCR call in this wave.
- No deployment changes; local verification only.
