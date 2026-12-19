from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import parse_positive_int
from app.core.errors import ApiError
from app.core.ratelimit import enforce_rate_limit
from app.core.request import get_client_ip
from app.core.validation import parse_query, read_json
from app.db.session import get_db
from app.schemas import (
    CreateReportIn,
    InstitutionsQuery,
    PracticeQuery,
    StartAttemptIn,
    SubmitAttemptIn,
    TimelineQuery,
)
from app.services import exam, institutions, reports, stats

router = APIRouter(prefix="/api/v1")


def _ok(data: dict, headers: dict[str, str] | None = None, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status, headers=headers or {})


@router.get("/stats/daily")
async def daily_stats(request: Request, db: AsyncSession = Depends(get_db)):
    data = await stats.record_visit_and_read_daily_stats(db, get_client_ip(request))
    return _ok(data, {"Cache-Control": "no-store"})


@router.get("/institutions")
async def list_institutions(request: Request, db: AsyncSession = Depends(get_db)):
    query = parse_query(request, InstitutionsQuery)
    items = await institutions.list_institution_cards(db, query.category)
    return _ok(
        {"items": items},
        {"Cache-Control": "public, s-maxage=60, stale-while-revalidate=300"},
    )


@router.get("/institutions/{slug}/papers")
async def institution_papers(
    slug: str, request: Request, db: AsyncSession = Depends(get_db)
):
    query = parse_query(request, TimelineQuery)
    timeline = await institutions.get_institution_timeline(
        db, slug, query.cursor, query.limit
    )
    if timeline is None:
        raise ApiError(404, "INSTITUTION_NOT_FOUND", "Institution was not found")
    return _ok(
        timeline,
        {"Cache-Control": "public, s-maxage=60, stale-while-revalidate=300"},
    )


@router.get("/papers/{paper_id}")
async def paper_meta(paper_id: str, db: AsyncSession = Depends(get_db)):
    pid = parse_positive_int(paper_id, "INVALID_PAPER_ID", "Paper")
    meta = await institutions.get_paper_meta(db, pid)
    return _ok(
        meta,
        {"Cache-Control": "public, s-maxage=60, stale-while-revalidate=300"},
    )


@router.post("/papers/{paper_id}/start")
async def paper_start(paper_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    pid = parse_positive_int(paper_id, "INVALID_PAPER_ID", "Paper")
    await enforce_rate_limit("start", get_client_ip(request), 30, 600)
    body = await read_json(request, StartAttemptIn)
    data = await exam.start_attempt(db, pid, body.model_dump())
    return _ok(data, {"Cache-Control": "no-store"})


@router.post("/papers/{paper_id}/submit")
async def paper_submit(paper_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    pid = parse_positive_int(paper_id, "INVALID_PAPER_ID", "Paper")
    await enforce_rate_limit("submit", get_client_ip(request), 30, 600)
    body = await read_json(request, SubmitAttemptIn)
    data = await exam.submit_attempt(db, pid, body.model_dump())
    return _ok(data, {"Cache-Control": "no-store"})


@router.get("/papers/{paper_id}/practice")
async def paper_practice(
    paper_id: str, request: Request, db: AsyncSession = Depends(get_db)
):
    pid = parse_positive_int(paper_id, "INVALID_PAPER_ID", "Paper")
    await enforce_rate_limit("practice", get_client_ip(request), 60, 600)
    query = parse_query(request, PracticeQuery)
    data = await exam.get_practice_page(
        db, pid, cursor=query.cursor, limit=query.limit, section_id=query.sectionId
    )
    return _ok(data, {"Cache-Control": "no-store"})


@router.post("/reports")
async def create_report(request: Request, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit("reports", get_client_ip(request), 5, 3600)
    body = await read_json(request, CreateReportIn)
    data = await reports.create_report(db, body.model_dump())
    return _ok(data, status=201)
