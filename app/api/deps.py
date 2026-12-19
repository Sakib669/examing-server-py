from app.core.errors import ApiError


def parse_positive_int(value: str, code: str, label: str) -> int:
    if not value.isdigit():
        raise ApiError(400, code, f"{label} id is invalid")
    parsed = int(value)
    if parsed <= 0 or parsed > 9007199254740991:
        raise ApiError(400, code, f"{label} id is invalid")
    return parsed
