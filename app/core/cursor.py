import json

from app.core.errors import ApiError
from app.core.security import b64url_decode, b64url_encode


def encode_offset_cursor(offset: int) -> str:
    return b64url_encode(json.dumps({"o": offset}, separators=(",", ":")).encode("utf-8"))


def decode_offset_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        parsed = json.loads(b64url_decode(cursor).decode("utf-8"))
        offset = parsed.get("o") if isinstance(parsed, dict) else None
        if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0:
            return offset
    except Exception:
        pass
    raise ApiError(400, "INVALID_CURSOR", "Cursor is invalid")
