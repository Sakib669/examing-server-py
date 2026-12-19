import asyncio

from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import settings
from app.db.engine import build_engine


async def main() -> None:
    engine = build_engine()
    try:
        async with engine.connect() as connection:
            value = await connection.scalar(text("select 1"))
            if value != 1:
                raise RuntimeError("PostgreSQL check failed")
    finally:
        await engine.dispose()

    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        if await redis.ping() is not True:
            raise RuntimeError("Redis check failed")
    finally:
        await redis.aclose()

    print("OK: PostgreSQL + Redis connected")


if __name__ == "__main__":
    asyncio.run(main())
