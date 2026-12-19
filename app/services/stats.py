from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.date import add_days_to_date_key, date_key_to_date, dhaka_date_key
from app.core.errors import utcnow
from app.core.redis import get_redis
from app.core.security import hmac_hex
from app.models.analytics import DailyStats

STATS_TTL_SECONDS = 3 * 24 * 60 * 60


def _visitor_key(date_key: str) -> str:
    return f"examing:uv:{date_key}"


def _exams_key(date_key: str) -> str:
    return f"examing:exams:{date_key}"


async def _read_counter(key: str) -> int:
    raw = await get_redis().get(key)
    try:
        return int(raw) if raw is not None else 0
    except ValueError:
        return 0


async def record_visit_and_read_daily_stats(
    db: AsyncSession, ip: str, now: datetime | None = None
) -> dict:
    date_key = dhaka_date_key(now)
    redis = get_redis()
    visitor_hash = hmac_hex(f"{ip}:{date_key}", settings.exam_hmac_secret)[:32]

    await redis.pfadd(_visitor_key(date_key), visitor_hash)
    await redis.expire(_visitor_key(date_key), STATS_TTL_SECONDS)
    live_visitors = await redis.pfcount(_visitor_key(date_key))
    live_exams = await _read_counter(_exams_key(date_key))

    stored = await db.get(DailyStats, date_key_to_date(date_key))
    return {
        "date": date_key,
        "uniqueVisitors": max(live_visitors, stored.unique_visitors if stored else 0),
        "examsCompleted": max(live_exams, stored.exams_completed if stored else 0),
    }


async def increment_exams_completed(now: datetime | None = None) -> None:
    date_key = dhaka_date_key(now)
    redis = get_redis()
    await redis.incr(_exams_key(date_key))
    await redis.expire(_exams_key(date_key), STATS_TTL_SECONDS)


async def flush_daily_stats(db: AsyncSession, now: datetime | None = None) -> list[dict]:
    today = dhaka_date_key(now)
    dates = [add_days_to_date_key(today, -1), today]
    redis = get_redis()
    flushed: list[dict] = []
    stamp = utcnow()

    for date_key in dates:
        live_visitors = await redis.pfcount(_visitor_key(date_key))
        live_exams = await _read_counter(_exams_key(date_key))
        date_value = date_key_to_date(date_key)
        existing = await db.get(DailyStats, date_value)
        if existing is None and live_visitors == 0 and live_exams == 0:
            continue

        unique_visitors = max(live_visitors, existing.unique_visitors if existing else 0)
        exams_completed = max(live_exams, existing.exams_completed if existing else 0)
        if existing is None:
            db.add(
                DailyStats(
                    date=date_value,
                    unique_visitors=unique_visitors,
                    exams_completed=exams_completed,
                    updated_at=stamp,
                )
            )
        else:
            existing.unique_visitors = unique_visitors
            existing.exams_completed = exams_completed
            existing.updated_at = stamp

        flushed.append(
            {
                "date": date_key,
                "uniqueVisitors": unique_visitors,
                "examsCompleted": exams_completed,
            }
        )

    if flushed:
        await db.commit()
    return flushed
