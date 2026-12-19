from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import parse_positive_int
from app.core import admin_auth
from app.core.errors import ApiError
from app.core.ratelimit import enforce_rate_limit
from app.core.request import get_client_ip
from app.core.validation import parse_query, read_json
from app.db.session import get_db
from app.schemas import (
    AuditLogQuery,
    LoginIn,
    QuestionUpdateIn,
    ReportUpdateIn,
    ReportsQuery,
    TeamCreateIn,
    TeamUpdateIn,
)
from app.services import admin as admin_service
from app.services import imports as imports_service
from app.services import media as media_service

router = APIRouter(prefix="/api/v1/admin")


def _ok(data: dict, headers: dict[str, str] | None = None, status: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status, headers=headers or {})


# --- auth ---
@router.post("/auth/login")
async def login(request: Request, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit("admin-login", get_client_ip(request), 10, 600)
    body = await read_json(request, LoginIn)
    token, admin = await admin_service.login_admin(db, body.model_dump(), request)
    return _ok(
        {"admin": admin},
        {
            "Set-Cookie": admin_auth.admin_cookie_header(token),
            "Cache-Control": "no-store",
        },
    )


@router.post("/auth/logout")
async def logout():
    return _ok(
        {"ok": True},
        {"Set-Cookie": admin_auth.clear_admin_cookie_header(), "Cache-Control": "no-store"},
    )


@router.get("/auth/me")
async def me(request: Request, db: AsyncSession = Depends(get_db)):
    admin = await admin_auth.require_admin(request, db, "read")
    return _ok({"admin": admin}, {"Cache-Control": "no-store"})


# --- team ---
@router.get("/team")
async def team_list(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    items = await admin_service.list_team_members(db)
    return _ok({"items": items}, {"Cache-Control": "no-store"})


@router.post("/team")
async def team_create(request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "super")
    body = await read_json(request, TeamCreateIn)
    admin = await admin_service.create_team_member(db, body.model_dump(), actor, request)
    return _ok({"admin": admin}, status=201)


@router.patch("/team")
async def team_update(request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "super")
    body = await read_json(request, TeamUpdateIn)
    admin = await admin_service.update_team_member(db, body.model_dump(), actor, request)
    return _ok({"admin": admin})


# --- audit logs ---
@router.get("/audit-logs")
async def audit_logs(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    query = parse_query(request, AuditLogQuery)
    items = await admin_service.list_audit_logs(
        db, limit=query.limit, admin_user_id=query.adminUserId
    )
    return _ok({"items": items}, {"Cache-Control": "no-store"})


# --- media ---
@router.get("/media")
async def media_list(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    items = await media_service.list_media_assets(db)
    return _ok({"items": items}, {"Cache-Control": "no-store"})


@router.post("/media")
async def media_upload(request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "write")
    try:
        form = await request.form()
    except Exception:
        raise ApiError(400, "INVALID_FORM", "Send multipart form data with a file field")
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read") or not hasattr(upload, "filename"):
        raise ApiError(400, "INVALID_FORM", "A file field is required")
    raw_batch = form.get("batchId")
    batch_id = int(raw_batch) if isinstance(raw_batch, str) and raw_batch.isdigit() else None
    data = await upload.read()
    asset = await media_service.upload_media(
        db, upload.filename, upload.content_type, data, batch_id
    )
    view = media_service.asset_view(asset)
    await admin_auth.write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="CREATE",
        target_type="MediaAsset",
        target_id=asset.id,
        after_json={
            "url": asset.url,
            "sha256Hash": asset.sha256_hash,
            "status": asset.status,
        },
        request=request,
    )
    return _ok({"asset": view}, status=201)


# --- imports ---
@router.get("/imports")
async def imports_list(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    items = await imports_service.list_import_batches(db)
    return _ok({"items": items}, {"Cache-Control": "no-store"})


@router.post("/imports")
async def imports_create(request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "write")
    from app.schemas import ImportPaperIn

    body = await read_json(request, ImportPaperIn)
    result = await imports_service.run_import(db, body.model_dump(), actor, request)
    return _ok(result, status=200 if result["replayed"] else 201)


# --- papers ---
@router.get("/papers")
async def papers_list(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    items = await admin_service.list_admin_papers(db)
    return _ok({"items": items}, {"Cache-Control": "no-store"})


@router.patch("/papers/{paper_id}/publish")
async def paper_publish(paper_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "write")
    pid = parse_positive_int(paper_id, "INVALID_PAPER_ID", "Paper")
    result = await admin_service.publish_paper(db, pid, actor, request)
    return _ok(result)


# --- questions ---
@router.get("/questions/{question_id}")
async def question_get(question_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    qid = parse_positive_int(question_id, "INVALID_QUESTION_ID", "Question")
    question = await admin_service.get_question_for_admin(db, qid)
    return _ok({"question": question}, {"Cache-Control": "no-store"})


@router.patch("/questions/{question_id}")
async def question_update(question_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "write")
    qid = parse_positive_int(question_id, "INVALID_QUESTION_ID", "Question")
    body = await read_json(request, QuestionUpdateIn)
    question = await admin_service.update_question(db, qid, body.model_dump(), actor, request)
    return _ok({"question": question})


# --- reports ---
@router.get("/reports")
async def reports_list(request: Request, db: AsyncSession = Depends(get_db)):
    await admin_auth.require_admin(request, db, "read")
    query = parse_query(request, ReportsQuery)
    items = await admin_service.list_reports(db, query.status)
    return _ok({"items": items}, {"Cache-Control": "no-store"})


@router.patch("/reports/{report_id}")
async def report_update(report_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    actor = await admin_auth.require_admin(request, db, "write")
    rid = parse_positive_int(report_id, "INVALID_REPORT_ID", "Report")
    body = await read_json(request, ReportUpdateIn)
    report = await admin_service.update_report(db, rid, body.status, actor, request)
    return _ok({"report": report})
