# Examing — Hybrid Server

FastAPI + SQLAlchemy 2.0 (`NullPool`) + PostgreSQL + Redis backend mirroring `/api/v1/*`.

```bash
cp .env.example .env   # then fill local values
uv sync
uv run python scripts/check_connections.py
uv run uvicorn app.main:app --reload --port 8000
```

Python 3.12, managed with `uv`. Never commit `.env`, `local-pdfs/`, or secrets.
