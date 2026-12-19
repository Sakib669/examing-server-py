from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")


def dhaka_date_key(now: datetime | None = None) -> str:
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(DHAKA).strftime("%Y-%m-%d")


def add_days_to_date_key(date_key: str, delta: int) -> str:
    return (date.fromisoformat(date_key) + timedelta(days=delta)).isoformat()


def date_key_to_date(date_key: str) -> date:
    return date.fromisoformat(date_key)
