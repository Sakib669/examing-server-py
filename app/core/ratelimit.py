from app.core.errors import ApiError
from app.core.redis import get_redis

# ponytail: fixed window counter, same key format and limits as fullstack-app.
async def enforce_rate_limit(route: str, ip: str, limit: int, window_seconds: int) -> None:
    key = f"examing:rl:{route}:{ip}"
    redis = get_redis()
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    if count > limit:
        raise ApiError(
            429,
            "RATE_LIMITED",
            "Too many requests. Please wait a while.",
            {"Retry-After": str(window_seconds)},
        )
