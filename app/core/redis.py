import asyncio
import json
import urllib.request
from typing import Any

from redis.asyncio import Redis

from app.core.config import settings


class RedisAdapter:
    async def get(self, key: str) -> str | None:
        raise NotImplementedError

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        exat: int | None = None,
        nx: bool = False,
    ) -> str | None:
        raise NotImplementedError

    async def delete(self, key: str) -> int:
        raise NotImplementedError

    async def incr(self, key: str) -> int:
        raise NotImplementedError

    async def expire(self, key: str, seconds: int) -> int:
        raise NotImplementedError

    async def pfadd(self, key: str, element: str) -> int:
        raise NotImplementedError

    async def pfcount(self, key: str) -> int:
        raise NotImplementedError

    async def ping(self) -> str:
        raise NotImplementedError


def _set_args(
    key: str,
    value: str,
    ex: int | None,
    exat: int | None,
    nx: bool,
) -> list[str | int]:
    args: list[str | int] = ["SET", key, value]
    if ex:
        args.extend(["EX", ex])
    if exat:
        args.extend(["EXAT", exat])
    if nx:
        args.append("NX")
    return args


class LocalRedisAdapter(RedisAdapter):
    def __init__(self, url: str) -> None:
        self._client = Redis.from_url(
            url,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=5,
        )

    async def get(self, key: str) -> str | None:
        value = await self._client.get(key)
        return None if value is None else str(value)

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        exat: int | None = None,
        nx: bool = False,
    ) -> str | None:
        result = await self._client.set(key, value, ex=ex, exat=exat, nx=nx or None)
        return "OK" if result else None

    async def delete(self, key: str) -> int:
        return int(await self._client.delete(key))

    async def incr(self, key: str) -> int:
        return int(await self._client.incr(key))

    async def expire(self, key: str, seconds: int) -> int:
        return int(bool(await self._client.expire(key, seconds)))

    async def pfadd(self, key: str, element: str) -> int:
        return int(await self._client.pfadd(key, element))

    async def pfcount(self, key: str) -> int:
        return int(await self._client.pfcount(key))

    async def ping(self) -> str:
        result = await self._client.ping()
        return "PONG" if result else str(result)


class UpstashRedisAdapter(RedisAdapter):
    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token

    def _command_sync(self, args: list[str | int]) -> Any:
        request = urllib.request.Request(
            self._url,
            data=json.dumps(args).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("error"):
            raise RuntimeError(f"Upstash Redis error: {payload['error']}")
        return payload.get("result") if isinstance(payload, dict) else None

    async def _command(self, args: list[str | int]) -> Any:
        return await asyncio.to_thread(self._command_sync, args)

    async def get(self, key: str) -> str | None:
        result = await self._command(["GET", key])
        return None if result is None else str(result)

    async def set(
        self,
        key: str,
        value: str,
        *,
        ex: int | None = None,
        exat: int | None = None,
        nx: bool = False,
    ) -> str | None:
        result = await self._command(_set_args(key, value, ex, exat, nx))
        return None if result is None else str(result)

    async def delete(self, key: str) -> int:
        return int(await self._command(["DEL", key]))

    async def incr(self, key: str) -> int:
        return int(await self._command(["INCR", key]))

    async def expire(self, key: str, seconds: int) -> int:
        return int(await self._command(["EXPIRE", key, seconds]))

    async def pfadd(self, key: str, element: str) -> int:
        return int(await self._command(["PFADD", key, element]))

    async def pfcount(self, key: str) -> int:
        return int(await self._command(["PFCOUNT", key]))

    async def ping(self) -> str:
        return str(await self._command(["PING"]))


_redis: RedisAdapter | None = None


def get_redis() -> RedisAdapter:
    global _redis
    if _redis is None:
        if settings.environment == "production":
            _redis = UpstashRedisAdapter(
                settings.upstash_redis_rest_url or "",
                settings.upstash_redis_rest_token or "",
            )
        else:
            _redis = LocalRedisAdapter(settings.redis_url or "redis://127.0.0.1:6379")
    return _redis
