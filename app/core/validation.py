import json
import re

from fastapi import Request
from pydantic import BaseModel, ValidationError

from app.core.errors import ApiError

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def is_media_url(value: str) -> bool:
    if value.startswith("/"):
        return not value.startswith("//") and ".." not in value
    return value.startswith("http://") or value.startswith("https://")


def _error_detail(error: ValidationError) -> str:
    parts: list[str] = []
    for issue in error.errors():
        loc = ".".join(str(part) for part in issue.get("loc", ())) or "body"
        parts.append(f"{loc}: {issue.get('msg', 'Invalid value')}")
    return "; ".join(parts)


async def read_json(request: Request, schema: type[BaseModel]) -> BaseModel:
    try:
        raw = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        raise ApiError(400, "INVALID_JSON", "Request body must be valid JSON")
    try:
        return schema.model_validate(raw)
    except ValidationError as error:
        raise ApiError(400, "VALIDATION_ERROR", _error_detail(error))


def parse_query(request: Request, schema: type[BaseModel]) -> BaseModel:
    raw = {key: value for key, value in request.query_params.items()}
    try:
        return schema.model_validate(raw)
    except ValidationError as error:
        raise ApiError(400, "VALIDATION_ERROR", _error_detail(error))
