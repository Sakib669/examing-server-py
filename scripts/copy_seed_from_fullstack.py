"""Copy seed/test rows from a local fullstack database into the hybrid database.

Usage:
    SEED_SOURCE_DATABASE_URL=postgresql://... uv run python scripts/copy_seed_from_fullstack.py
    uv run python scripts/copy_seed_from_fullstack.py --source-url postgresql://...

The source URL is read from the environment or CLI only and never stored.
"""

import argparse
import asyncio
import os
import sys

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.models  # noqa: F401
from app.db.base import Base
from app.db.engine import _asyncpg_url, build_engine

TABLE_ORDER = [
    "subjects",
    "chapters",
    "institutions",
    "cluster_memberships",
    "exam_papers",
    "exam_section_groups",
    "exam_sections",
    "question_passages",
    "questions",
    "question_solutions",
    "question_revisions",
    "question_reports",
    "admin_users",
    "admin_audit_logs",
    "import_batches",
    "media_assets",
    "daily_stats",
    "biology_atlas_models",
]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", default=os.environ.get("SEED_SOURCE_DATABASE_URL"))
    args = parser.parse_args()
    if not args.source_url:
        raise SystemExit("Set SEED_SOURCE_DATABASE_URL or pass --source-url")

    source_engine = create_async_engine(_asyncpg_url(args.source_url))
    target_engine = build_engine()
    tables = Base.metadata.tables
    try:
        async with source_engine.connect() as source, target_engine.begin() as target:
            quoted = ", ".join(f'"{name}"' for name in reversed(TABLE_ORDER))
            await target.execute(text(f"TRUNCATE {quoted} RESTART IDENTITY CASCADE"))

            for name in TABLE_ORDER:
                table = tables[name]
                result = await source.execute(select(table))
                rows = [dict(row._mapping) for row in result]
                if rows:
                    chunk_size = max(1, min(1500, 30000 // max(1, len(table.c))))
                    for i in range(0, len(rows), chunk_size):
                        await target.execute(table.insert(), rows[i : i + chunk_size])
                print(f"{name}: {len(rows)} rows")

            for name in TABLE_ORDER:
                table = tables[name]
                if "id" not in table.c:
                    continue
                await target.execute(
                    text(
                        "SELECT setval(pg_get_serial_sequence(:table_name, 'id'), "
                        "COALESCE((SELECT MAX(id) FROM " + f'"{name}"' + "), 1), "
                        f"EXISTS (SELECT 1 FROM \"{name}\"))"
                    ),
                    {"table_name": name},
                )
        print("OK: seed copied from fullstack database")
    finally:
        await source_engine.dispose()
        await target_engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
