from urllib.parse import unquote

from fastapi import Request

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import safe_equal


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    real_ip = request.headers.get("x-real-ip")
    if real_ip and real_ip.strip():
        return real_ip.strip()
    return "unknown"


def get_approx_location(request: Request) -> str | None:
    city = request.headers.get("x-vercel-ip-city")
    country = request.headers.get("x-vercel-ip-country")
    parts = [part for part in (city, country) if part]
    if not parts:
        return None
    return unquote(", ".join(parts))


def get_device_label(user_agent: str | None) -> str | None:
    if not user_agent:
        return None
    if "Edg/" in user_agent:
        browser = "Edge"
    elif "Chrome/" in user_agent:
        browser = "Chrome"
    elif "Firefox/" in user_agent:
        browser = "Firefox"
    elif "Safari/" in user_agent:
        browser = "Safari"
    else:
        browser = "Browser"
    if "Android" in user_agent:
        os_name = "Android"
    elif "iPhone" in user_agent or "iPad" in user_agent:
        os_name = "iOS"
    elif "Windows" in user_agent:
        os_name = "Windows"
    elif "Mac OS X" in user_agent:
        os_name = "macOS"
    elif "Linux" in user_agent:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"
    return f"{browser} on {os_name}"


def require_cron_secret(request: Request) -> None:
    header = request.headers.get("authorization")
    bearer = header[7:].strip() if header and header.startswith("Bearer ") else None
    candidate = bearer or (request.headers.get("x-cron-secret") or "").strip()
    if not candidate or not safe_equal(candidate, settings.cron_secret):
        raise ApiError(401, "UNAUTHORIZED", "Cron secret is missing or invalid")
