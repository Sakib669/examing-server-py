import asyncio
import hashlib
import io
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 16_000_000
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import ApiError, iso_z, utcnow
from app.models.imports import MediaAsset

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "public" / "uploads"


def _compress_image(input_bytes: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(input_bytes)) as image:
            image.load()
            image = ImageOps.exif_transpose(image)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            image.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="WEBP", quality=78)
            return output.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
        raise ApiError(400, "INVALID_IMAGE", "File is not a readable image")


def _upload_cdn(storage_key: str, data: bytes) -> str:
    target = f"{settings.cdn_base_url.rstrip('/')}/{storage_key}"
    request = urllib.request.Request(
        target,
        data=data,
        headers={
            "Authorization": f"Bearer {settings.cdn_upload_token}",
            "Content-Type": "image/webp",
        },
        method="PUT",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            if response.status >= 400:
                raise ApiError(502, "CDN_UPLOAD_FAILED", "Media CDN rejected the upload")
    except ApiError:
        raise
    except Exception:
        raise ApiError(502, "CDN_UPLOAD_FAILED", "Media CDN rejected the upload")
    return target


def _write_local(digest: str, data: bytes) -> str:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOAD_DIR / f"{digest}.webp").write_bytes(data)
    return f"/uploads/{digest}.webp"


def asset_view(asset: MediaAsset) -> dict:
    return {
        "id": asset.id,
        "url": asset.url,
        "sha256Hash": asset.sha256_hash,
        "status": asset.status,
        "storageKey": asset.storage_key,
        "createdAt": iso_z(asset.created_at),
    }


async def upload_media(
    db: AsyncSession,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    batch_id: int | None = None,
) -> MediaAsset:
    if content_type not in ALLOWED_TYPES:
        raise ApiError(
            400, "UNSUPPORTED_MEDIA", "Only PNG, JPEG, WebP and GIF images are allowed"
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "FILE_TOO_LARGE", "Image must be 5 MB or smaller")

    compressed = await asyncio.to_thread(_compress_image, data)
    digest = hashlib.sha256(compressed).hexdigest()
    storage_key = f"examing/{digest}.webp"

    existing = await db.scalar(select(MediaAsset).where(MediaAsset.sha256_hash == digest))
    if existing is not None and existing.status != "PURGED":
        return existing

    if settings.cdn_upload_token and settings.cdn_base_url:
        url = await asyncio.to_thread(_upload_cdn, storage_key, compressed)
    else:
        url = await asyncio.to_thread(_write_local, digest, compressed)

    if existing is not None:
        existing.url = url
        existing.storage_key = storage_key
        existing.status = "PENDING"
        if batch_id is not None:
            existing.batch_id = batch_id
        await db.commit()
        await db.refresh(existing)
        return existing

    now = utcnow()
    asset = MediaAsset(
        sha256_hash=digest,
        url=url,
        storage_key=storage_key,
        status="PENDING",
        batch_id=batch_id,
        created_at=now,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return asset


async def list_media_assets(db: AsyncSession) -> list[dict]:
    rows = (
        await db.scalars(
            select(MediaAsset).order_by(MediaAsset.created_at.desc()).limit(100)
        )
    ).all()
    return [asset_view(row) for row in rows]


async def cleanup_orphan_assets(db: AsyncSession) -> dict:
    cutoff = utcnow() - timedelta(hours=24)
    orphans = (
        await db.scalars(
            select(MediaAsset)
            .where(MediaAsset.status == "PENDING", MediaAsset.created_at < cutoff)
            .limit(500)
        )
    ).all()

    def _remove_local(storage_key: str) -> None:
        if not storage_key.startswith("examing/"):
            return
        filename = storage_key[len("examing/") :]
        if "/" in filename or ".." in filename:
            return
        try:
            (UPLOAD_DIR / filename).unlink(missing_ok=True)
        except OSError:
            pass

    for asset in orphans:
        await asyncio.to_thread(_remove_local, asset.storage_key)

    if orphans:
        for asset in orphans:
            asset.status = "PURGED"
        await db.commit()
    return {"purged": len(orphans)}
