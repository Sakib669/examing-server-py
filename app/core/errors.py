from datetime import datetime, timezone
from decimal import Decimal


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


def utcnow() -> datetime:
    """Naive UTC datetime matching Prisma's timestamp(3) columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso_z(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def dec_str(value: Decimal | int | float | str | None) -> str | None:
    """Format a decimal the way Prisma's Decimal.toString() does (no trailing zeros)."""
    if value is None:
        return None
    text = str(value)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("", "-0"):
        return "0"
    return text


def parse_positive_int(value: str) -> int:
    if not value.isdigit():
        raise ValueError("not an integer")
    parsed = int(value)
    if parsed <= 0 or parsed > 9007199254740991:
        raise ValueError("out of range")
    return parsed
