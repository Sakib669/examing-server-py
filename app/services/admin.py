from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.admin_auth import (
    create_admin_session_token,
    has_permission,
    to_admin_view,
    write_audit_log,
)
from app.core.errors import ApiError, iso_z, utcnow
from app.core.redis import get_redis
from app.core.security import hash_password, verify_password
from app.models.admin import AdminAuditLog, AdminUser
from app.models.exam import ExamPaper, ExamSection, ExamSectionGroup
from app.models.institution import Institution
from app.models.question import Question, QuestionRevision, QuestionSolution
from app.models.report import QuestionReport
from app.models.subject import Chapter, Subject


_dummy_password_hash: str | None = None


async def _unknown_user_password_check(password: str) -> bool:
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = await hash_password("examing-dummy-password")
    return await verify_password(_dummy_password_hash, password)


async def login_admin(db: AsyncSession, input_data: dict, request) -> tuple[str, dict]:
    email = input_data["email"].strip().lower()
    user = await db.scalar(select(AdminUser).where(AdminUser.email == email))
    password_ok = (
        await verify_password(user.password_hash, input_data["password"])
        if user
        else await _unknown_user_password_check(input_data["password"])
    )
    if user is None or not password_ok:
        await write_audit_log(
            db,
            admin_user_id=user.id if user else None,
            action="LOGIN_FAILED",
            after_json={"email": email},
            request=request,
        )
        raise ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password")

    if user.is_suspended:
        await write_audit_log(
            db,
            admin_user_id=user.id,
            action="LOGIN_FAILED",
            after_json={"reason": "suspended"},
            request=request,
        )
        raise ApiError(403, "ACCOUNT_SUSPENDED", "This account is suspended")

    await write_audit_log(
        db, admin_user_id=user.id, action="LOGIN_SUCCESS", request=request
    )
    token = create_admin_session_token(user)
    return token, to_admin_view(user)


async def list_team_members(db: AsyncSession) -> list[dict]:
    users = (await db.scalars(select(AdminUser).order_by(AdminUser.id))).all()
    return [to_admin_view(user) for user in users]


async def create_team_member(db: AsyncSession, input_data: dict, actor: dict, request) -> dict:
    email = input_data["email"].strip().lower()
    existing = await db.scalar(select(AdminUser.id).where(AdminUser.email == email))
    if existing is not None:
        raise ApiError(409, "EMAIL_IN_USE", "An admin with this email already exists")
    password_hash = await hash_password(input_data["password"])
    created = AdminUser(
        email=email,
        name=input_data["name"].strip(),
        password_hash=password_hash,
        role=input_data.get("role", "EDITOR"),
        can_read=input_data.get("canRead", True),
        can_write=input_data.get("canWrite", False),
        can_delete=input_data.get("canDelete", False),
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(created)
    await db.commit()
    await db.refresh(created)
    view = to_admin_view(created)
    await write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="CREATE",
        target_type="AdminUser",
        target_id=created.id,
        after_json=view,
        request=request,
    )
    return view


async def update_team_member(db: AsyncSession, input_data: dict, actor: dict, request) -> dict:
    target = await db.get(AdminUser, input_data["adminId"])
    if target is None:
        raise ApiError(404, "ADMIN_NOT_FOUND", "Admin account was not found")

    if target.id == actor["id"] and (
        input_data.get("isSuspended") is True
        or (input_data.get("role") is not None and input_data.get("role") != "SUPER_ADMIN")
    ):
        raise ApiError(400, "SELF_LOCKOUT", "You cannot suspend or demote your own account")

    before = to_admin_view(target)
    target.session_version = target.session_version + 1
    if input_data.get("role") is not None:
        target.role = input_data["role"]
    if input_data.get("canRead") is not None:
        target.can_read = input_data["canRead"]
    if input_data.get("canWrite") is not None:
        target.can_write = input_data["canWrite"]
    if input_data.get("canDelete") is not None:
        target.can_delete = input_data["canDelete"]
    if input_data.get("isSuspended") is not None:
        target.is_suspended = input_data["isSuspended"]
    target.updated_at = utcnow()
    await db.commit()
    await db.refresh(target)

    try:
        await get_redis().delete(f"examing:admin:auth:{target.id}")
    except Exception:
        pass

    after = to_admin_view(target)
    await write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="PERMISSION_CHANGED",
        target_type="AdminUser",
        target_id=target.id,
        before_json=before,
        after_json=after,
        request=request,
    )
    return after


async def list_audit_logs(
    db: AsyncSession, *, limit: int = 50, admin_user_id: int | None = None
) -> list[dict]:
    query = (
        select(AdminAuditLog)
        .options(selectinload(AdminAuditLog.admin_user))
        .order_by(AdminAuditLog.created_at.desc())
        .limit(limit)
    )
    if admin_user_id is not None:
        query = query.where(AdminAuditLog.admin_user_id == admin_user_id)
    rows = (await db.scalars(query)).all()
    return [
        {
            "id": row.id,
            "adminUserId": row.admin_user_id,
            "action": row.action,
            "targetType": row.target_type,
            "targetId": row.target_id,
            "beforeJson": row.before_json,
            "afterJson": row.after_json,
            "ipAddress": row.ip_address,
            "approxLocation": row.approx_location,
            "deviceLabel": row.device_label,
            "createdAt": iso_z(row.created_at),
            "adminUser": {
                "email": row.admin_user.email,
                "name": row.admin_user.name,
            }
            if row.admin_user is not None
            else None,
        }
        for row in rows
    ]


def _solution_view(solution: QuestionSolution) -> dict:
    return {
        "id": solution.id,
        "methodType": solution.method_type,
        "titleBn": solution.title_bn,
        "contentText": solution.content_text,
        "imageUrl": solution.image_url,
        "sortOrder": solution.sort_order,
        "isPrimary": solution.is_primary,
    }


def _question_view(question: Question) -> dict:
    return {
        "id": question.id,
        "sectionId": question.section_id,
        "subjectId": question.subject_id,
        "chapterId": question.chapter_id,
        "questionNo": question.question_no,
        "bodyText": question.body_text,
        "imageUrl": question.image_url,
        "optionsJson": question.options_json,
        "correctKey": question.correct_key,
        "updatedAt": iso_z(question.updated_at),
        "solutions": [
            _solution_view(solution)
            for solution in sorted(question.solutions, key=lambda item: item.sort_order or 0)
        ],
    }


async def get_question_for_admin(db: AsyncSession, question_id: int) -> dict:
    question = await db.scalar(
        select(Question)
        .options(selectinload(Question.solutions))
        .where(Question.id == question_id)
    )
    if question is None:
        raise ApiError(404, "QUESTION_NOT_FOUND", "Question was not found")

    subject = await db.get(Subject, question.subject_id)
    section = await db.get(ExamSection, question.section_id)
    group = await db.get(ExamSectionGroup, section.group_id) if section is not None else None
    paper = await db.get(ExamPaper, group.paper_id) if group is not None else None
    institution = await db.get(Institution, paper.institution_id) if paper is not None else None
    chapters = (
        await db.scalars(
            select(Chapter)
            .where(Chapter.subject_id == question.subject_id)
            .order_by(Chapter.order_no.asc())
        )
    ).all()

    data = _question_view(question)
    data["subject"] = {"id": subject.id, "nameBn": subject.name_bn} if subject else None
    data["section"] = (
        {
            "titleBn": section.title_bn,
            "group": {
                "paperId": group.paper_id if group else None,
                "paper": {
                    "unitOrGroup": paper.unit_or_group,
                    "sessionLabel": paper.session_label,
                    "institution": {"nameBn": institution.name_bn} if institution else None,
                }
                if paper
                else None,
            },
        }
        if section
        else None
    )
    data["chapters"] = [
        {"id": chapter.id, "nameBn": chapter.name_bn, "orderNo": chapter.order_no}
        for chapter in chapters
    ]
    return data


async def update_question(
    db: AsyncSession, question_id: int, input_data: dict, actor: dict, request
) -> dict:
    option_keys = [option["key"] for option in input_data["options"]]
    if len(set(option_keys)) != len(option_keys):
        raise ApiError(400, "VALIDATION_ERROR", "Option keys must be unique")
    if input_data["correctKey"] not in option_keys:
        raise ApiError(400, "VALIDATION_ERROR", "correctKey must match one of the options")

    existing = await db.scalar(
        select(Question)
        .options(selectinload(Question.solutions))
        .where(Question.id == question_id)
    )
    if existing is None:
        raise ApiError(404, "QUESTION_NOT_FOUND", "Question was not found")

    paper_id = await db.scalar(
        select(ExamSectionGroup.paper_id)
        .join(ExamSection, ExamSection.group_id == ExamSectionGroup.id)
        .where(ExamSection.id == existing.section_id)
    )

    chapter_id = input_data.get("chapterId")
    if chapter_id is not None:
        chapter = await db.get(Chapter, chapter_id)
        if chapter is None or chapter.subject_id != existing.subject_id:
            raise ApiError(400, "INVALID_CHAPTER", "Chapter does not belong to this subject")

    before_json = {
        "bodyText": existing.body_text,
        "imageUrl": existing.image_url,
        "optionsJson": existing.options_json,
        "correctKey": existing.correct_key,
        "chapterId": existing.chapter_id,
        "solutions": [_solution_view(solution) for solution in existing.solutions],
    }

    db.add(
        QuestionRevision(
            question_id=existing.id,
            prev_body_text=existing.body_text,
            prev_correct_key=existing.correct_key,
            prev_solutions_json=[_solution_view(solution) for solution in existing.solutions],
            edit_reason=input_data.get("editReason"),
            edited_at=utcnow(),
        )
    )

    existing.body_text = input_data["bodyText"]
    if "imageUrl" in input_data:
        existing.image_url = input_data.get("imageUrl")
    existing.options_json = [
        {
            "key": option["key"],
            "text": option["text"],
            "imageUrl": option.get("imageUrl") if option.get("imageUrl") is not None else None,
        }
        for option in input_data["options"]
    ]
    existing.correct_key = input_data["correctKey"]
    if "chapterId" in input_data:
        existing.chapter_id = input_data.get("chapterId")
    existing.updated_at = utcnow()

    if input_data.get("solutions") is not None:
        await db.execute(
            QuestionSolution.__table__.delete().where(QuestionSolution.question_id == existing.id)
        )
        for index, solution in enumerate(input_data["solutions"]):
            db.add(
                QuestionSolution(
                    question_id=existing.id,
                    method_type=solution.get("methodType", "STANDARD"),
                    title_bn=solution["titleBn"],
                    content_text=solution["contentText"],
                    image_url=solution.get("imageUrl"),
                    sort_order=index,
                    is_primary=solution.get("isPrimary")
                    if solution.get("isPrimary") is not None
                    else index == 0,
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )

    await db.execute(
        QuestionReport.__table__.update()
        .where(QuestionReport.question_id == existing.id, QuestionReport.status == "OPEN")
        .values(status="RESOLVED")
    )
    if paper_id is not None:
        paper = await db.get(ExamPaper, paper_id)
        if paper is not None:
            paper.version = paper.version + 1
            paper.updated_at = utcnow()
    await db.commit()

    refreshed = await db.scalar(
        select(Question)
        .options(selectinload(Question.solutions))
        .where(Question.id == existing.id)
        .execution_options(populate_existing=True)
    )
    assert refreshed is not None
    await db.refresh(refreshed, attribute_names=["solutions"])

    if paper_id is not None:
        try:
            await get_redis().delete(f"examing:keys:{paper_id}")
        except Exception:
            pass

    after_view = _question_view(refreshed)
    await write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="UPDATE",
        target_type="Question",
        target_id=existing.id,
        before_json=before_json,
        after_json={
            "bodyText": after_view["bodyText"],
            "imageUrl": after_view["imageUrl"],
            "optionsJson": after_view["optionsJson"],
            "correctKey": after_view["correctKey"],
            "chapterId": after_view["chapterId"],
            "solutions": after_view["solutions"],
        },
        request=request,
    )
    return after_view


async def list_admin_papers(db: AsyncSession) -> list[dict]:
    rows = (
        await db.scalars(
            select(ExamPaper)
            .options(
                selectinload(ExamPaper.institution),
                selectinload(ExamPaper.section_groups)
                .selectinload(ExamSectionGroup.sections)
                .selectinload(ExamSection.questions),
            )
            .order_by(ExamPaper.status.asc(), ExamPaper.id.desc())
            .limit(200)
        )
    ).all()
    result: list[dict] = []
    for row in rows:
        question_count = sum(
            len(section.questions) for group in row.section_groups for section in group.sections
        )
        result.append(
            {
                "id": row.id,
                "status": row.status,
                "version": row.version,
                "unitOrGroup": row.unit_or_group,
                "sessionLabel": row.session_label,
                "shiftLabel": row.shift_label,
                "examStage": row.exam_stage,
                "totalPrintedQuestions": row.total_printed_questions,
                "maxAnswerableQuestions": row.max_answerable_questions,
                "updatedAt": iso_z(row.updated_at),
                "institution": {
                    "slug": row.institution.slug,
                    "nameBn": row.institution.name_bn,
                    "shortCode": row.institution.short_code,
                },
                "questionCount": question_count,
            }
        )
    return result


async def publish_paper(db: AsyncSession, paper_id: int, actor: dict, request) -> dict:
    paper = await db.scalar(
        select(ExamPaper)
        .options(
            selectinload(ExamPaper.section_groups)
            .selectinload(ExamSectionGroup.sections)
            .selectinload(ExamSection.questions)
        )
        .where(ExamPaper.id == paper_id)
    )
    if paper is None:
        raise ApiError(404, "PAPER_NOT_FOUND", "Paper was not found")
    question_count = sum(
        len(section.questions) for group in paper.section_groups for section in group.sections
    )
    if paper.status == "PUBLISHED":
        return {
            "id": paper.id,
            "status": paper.status,
            "version": paper.version,
            "questionCount": question_count,
        }
    if question_count == 0:
        raise ApiError(400, "EMPTY_PAPER", "Add at least one question before publishing")

    before_status = paper.status
    before_version = paper.version
    paper.status = "PUBLISHED"
    paper.version = paper.version + 1
    paper.updated_at = utcnow()
    await db.commit()

    try:
        await get_redis().delete(f"examing:keys:{paper.id}")
    except Exception:
        pass

    await write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="UPDATE",
        target_type="ExamPaper",
        target_id=paper.id,
        before_json={"status": before_status, "version": before_version},
        after_json={"status": paper.status, "version": paper.version},
        request=request,
    )
    return {
        "id": paper.id,
        "status": paper.status,
        "version": paper.version,
        "questionCount": question_count,
    }


async def list_reports(db: AsyncSession, status: str | None = None) -> list[dict]:
    query = (
        select(QuestionReport)
        .options(
            selectinload(QuestionReport.question)
            .selectinload(Question.subject),
            selectinload(QuestionReport.question)
            .selectinload(Question.section)
            .selectinload(ExamSection.group),
        )
        .order_by(QuestionReport.created_at.desc())
        .limit(100)
    )
    if status is not None:
        query = query.where(QuestionReport.status == status)
    rows = (await db.scalars(query)).all()
    result: list[dict] = []
    for row in rows:
        question = row.question
        section = question.section
        group = section.group
        result.append(
            {
                "id": row.id,
                "questionId": row.question_id,
                "issueType": row.issue_type,
                "note": row.note,
                "status": row.status,
                "createdAt": iso_z(row.created_at),
                "question": {
                    "id": question.id,
                    "questionNo": question.question_no,
                    "bodyText": question.body_text,
                    "correctKey": question.correct_key,
                    "subject": {"nameBn": question.subject.name_bn},
                    "section": {
                        "id": section.id,
                        "titleBn": section.title_bn,
                        "group": {
                            "paperId": group.paper_id,
                            "titleBn": group.title_bn,
                        },
                    },
                },
            }
        )
    return result


async def update_report(
    db: AsyncSession, report_id: int, status: str, actor: dict, request
) -> dict:
    existing = await db.get(QuestionReport, report_id)
    if existing is None:
        raise ApiError(404, "REPORT_NOT_FOUND", "Report was not found")
    if not has_permission(actor, "write"):
        raise ApiError(403, "FORBIDDEN", "Write permission is required")
    before_status = existing.status
    existing.status = status
    await db.commit()
    await write_audit_log(
        db,
        admin_user_id=actor["id"],
        action="UPDATE",
        target_type="QuestionReport",
        target_id=existing.id,
        before_json={"status": before_status},
        after_json={"status": existing.status},
        request=request,
    )
    return {"id": existing.id, "questionId": existing.question_id, "status": existing.status}
