from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.request import require_cron_secret
from app.db.session import get_db
from app.services import media as media_service
from app.services import stats as stats_service

router = APIRouter(prefix="/api/v1/cron")


def _ok(data: dict) -> JSONResponse:
    return JSONResponse(content=data, headers={"Cache-Control": "no-store"})


@router.get("/cleanup-orphans")
async def cleanup_orphans(request: Request, db: AsyncSession = Depends(get_db)):
    require_cron_secret(request)
    result = await media_service.cleanup_orphan_assets(db)
    return _ok(result)


@router.get("/flush-daily-stats")
async def flush_daily_stats(request: Request, db: AsyncSession = Depends(get_db)):
    require_cron_secret(request)
    items = await stats_service.flush_daily_stats(db)
    return _ok({"items": items})
