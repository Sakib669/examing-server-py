from typing import Any
from urllib.parse import unquote

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError, utcnow
from app.core.request import get_approx_location, get_client_ip, get_device_label
from app.core.security import sign_payload, verify_signed_payload
from app.models.admin import AdminAuditLog, AdminUser

ADMIN_COOKIE_NAME = "examing_admin"
ADMIN_SESSION_TTL_SECONDS = 8 * 60 * 60

AdminView = dict[str, Any]


def create_admin_session_token(user: AdminUser, now_ms: int | None = None) -> str:
    import time

    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    payload = {
        "adminId": user.id,
        "sessionVersion": user.session_version,
        "exp": now_ms + ADMIN_SESSION_TTL_SECONDS * 1000,
    }
    return sign_payload(payload, settings.admin_jwt_secret)


def admin_cookie_header(token: str) -> str:
    parts = [
        f"{ADMIN_COOKIE_NAME}={token}",
        "Path=/",
        "HttpOnly",
        "SameSite=Strict",
        f"Max-Age={ADMIN_SESSION_TTL_SECONDS}",
    ]
    if settings.environment == "production":
        parts.append("Secure")
    return "; ".join(parts)


def clear_admin_cookie_header() -> str:
    parts = [
        f"{ADMIN_COOKIE_NAME}=",
        "Path=/",
        "HttpOnly",
        "SameSite=Strict",
        "Max-Age=0",
    ]
    if settings.environment == "production":
        parts.append("Secure")
    return "; ".join(parts)


def read_cookie(request: Request, name: str) -> str | None:
    header = request.headers.get("cookie")
    if not header:
        return None
    for part in header.split(";"):
        index = part.find("=")
        if index <= 0:
            continue
        if part[:index].strip() == name:
            return unquote(part[index + 1 :].strip())
    return None


def to_admin_view(user: AdminUser) -> AdminView:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "canRead": user.can_read,
        "canWrite": user.can_write,
        "canDelete": user.can_delete,
        "isSuspended": user.is_suspended,
        "sessionVersion": user.session_version,
    }


async def get_admin_from_request(request: Request, db: AsyncSession) -> AdminView | None:
    import time

    token = read_cookie(request, ADMIN_COOKIE_NAME)
    if not token:
        return None
    payload = verify_signed_payload(token, settings.admin_jwt_secret)
    if not isinstance(payload, dict):
        return None
    admin_id = payload.get("adminId")
    session_version = payload.get("sessionVersion")
    exp = payload.get("exp")
    if (
        not isinstance(admin_id, int)
        or not isinstance(session_version, int)
        or not isinstance(exp, int)
        or exp < int(time.time() * 1000)
    ):
        return None

    user = await db.get(AdminUser, admin_id)
    if user is None or user.is_suspended or user.session_version != session_version:
        return None
    return to_admin_view(user)


def has_permission(admin: AdminView, permission: str) -> bool:
    if admin["isSuspended"]:
        return False
    if admin["role"] == "SUPER_ADMIN":
        return True
    if permission == "read":
        return bool(admin["canRead"])
    if permission == "write":
        return bool(admin["canWrite"])
    if permission == "delete":
        return bool(admin["canDelete"])
    return False


async def require_admin(request: Request, db: AsyncSession, permission: str) -> AdminView:
    admin = await get_admin_from_request(request, db)
    if not admin:
        raise ApiError(401, "UNAUTHORIZED", "Admin login required")
    if not has_permission(admin, permission):
        raise ApiError(403, "FORBIDDEN", "You do not have permission for this action")
    return admin


async def write_audit_log(
    db: AsyncSession,
    *,
    admin_user_id: int | None,
    action: str,
    request: Request,
    target_type: str | None = None,
    target_id: int | None = None,
    before_json: Any = None,
    after_json: Any = None,
) -> None:
    user_agent = request.headers.get("user-agent")
    db.add(
        AdminAuditLog(
            admin_user_id=admin_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            before_json=before_json,
            after_json=after_json,
            ip_address=get_client_ip(request),
            approx_location=get_approx_location(request),
            user_agent=user_agent,
            device_label=get_device_label(user_agent),
            created_at=utcnow(),
        )
    )
    await db.commit()
