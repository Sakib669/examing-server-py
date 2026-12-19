from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.admin_auth import write_audit_log
from app.core.errors import ApiError, iso_z, utcnow
from app.models.imports import ImportBatch, MediaAsset
from app.models.exam import ExamPaper, ExamSection, ExamSectionGroup
from app.models.institution import Institution
from app.models.question import Question, QuestionSolution
from app.models.subject import Chapter, Subject


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _collect_media_urls(input_data: dict) -> list[str]:
    urls: set[str] = set()
    for group in input_data["sectionGroups"]:
        for section in group["sections"]:
            for question in section["questions"]:
                if question.get("imageUrl"):
                    urls.add(question["imageUrl"])
                for option in question["options"]:
                    if option.get("imageUrl"):
                        urls.add(option["imageUrl"])
                for solution in question.get("solutions") or []:
                    if solution.get("imageUrl"):
                        urls.add(solution["imageUrl"])
    return list(urls)


async def _mark_batch_failed(db: AsyncSession, batch_id: int, error: Exception) -> None:
    try:
        batch = await db.get(ImportBatch, batch_id)
        if batch is not None:
            batch.status = "FAILED"
            batch.error_log = str(error)[:2000]
            batch.updated_at = utcnow()
            await db.commit()
    except Exception:
        await db.rollback()


async def run_import(db: AsyncSession, input_data: dict, actor: dict, request) -> dict:
    existing = await db.scalar(
        select(ImportBatch).where(ImportBatch.idempotency_key == input_data["idempotencyKey"])
    )
    if existing is not None and existing.status == "COMPLETED":
        return {
            "batchId": existing.id,
            "paperId": existing.paper_id,
            "status": existing.status,
            "replayed": True,
        }

    question_count = sum(
        len(section["questions"])
        for group in input_data["sectionGroups"]
        for section in group["sections"]
    )

    now = utcnow()
    if existing is not None:
        batch_id = existing.id
        existing.status = "PROCESSING"
        existing.error_log = None
        existing.retry_count = existing.retry_count + 1
        existing.updated_at = now
    else:
        batch = ImportBatch(
            idempotency_key=input_data["idempotencyKey"],
            admin_user_id=actor["id"],
            status="PROCESSING",
            total_questions=question_count,
            retry_count=0,
            created_at=now,
            updated_at=now,
        )
        db.add(batch)
        await db.commit()
        batch_id = batch.id
    if existing is not None:
        await db.commit()

    try:
        institution = await db.scalar(
            select(Institution).where(Institution.slug == input_data["institutionSlug"])
        )
        if institution is None:
            raise ApiError(
                400,
                "INVALID_IMPORT",
                f"Institution {input_data['institutionSlug']} was not found",
            )
        institution_id = institution.id

        media_urls = _collect_media_urls(input_data)
        assets = (
            (
                await db.scalars(
                    select(MediaAsset).where(MediaAsset.url.in_(media_urls))
                )
            ).all()
            if media_urls
            else []
        )
        asset_by_url = {asset.url: asset.id for asset in assets}
        await db.commit()

        async with db.begin():
            paper = ExamPaper(
                institution_id=institution_id,
                unit_or_group=input_data["unitOrGroup"],
                session_label=input_data["sessionLabel"],
                shift_label=input_data.get("shiftLabel", "Main"),
                exam_stage=input_data.get("examStage", "MAIN_MCQ"),
                target_groups=list(input_data.get("targetGroups") or ["SCIENCE"]),
                language=input_data.get("language", "BN"),
                mcq_duration_minutes=input_data["mcqDurationMinutes"],
                total_printed_questions=input_data["totalPrintedQuestions"],
                max_answerable_questions=input_data["maxAnswerableQuestions"],
                total_mcq_marks=_dec(input_data["totalMcqMarks"]),
                overall_pass_mark=_dec(input_data.get("overallPassMark")),
                second_timer_penalty=_dec(input_data.get("secondTimerPenalty")),
                admitted_second_timer_penalty=_dec(input_data.get("admittedSecondTimerPenalty")),
                has_written_part_skipped=bool(input_data.get("hasWrittenPartSkipped", False)),
                source_note_bn=input_data.get("sourceNoteBn"),
                status="DRAFT",
                version=1,
                updated_at=utcnow(),
            )
            db.add(paper)
            await db.flush()

            for group_index, group in enumerate(input_data["sectionGroups"]):
                rule_type = group.get("ruleType", "MANDATORY")
                section_group = ExamSectionGroup(
                    paper_id=paper.id,
                    title_bn=group["titleBn"],
                    applicant_stream=group.get("applicantStream"),
                    rule_type=rule_type,
                    pick_count=(group.get("pickCount") or 1)
                    if rule_type == "ELECTIVE_PICK_N"
                    else None,
                    sort_order=group_index,
                )
                db.add(section_group)
                await db.flush()

                for section_index, section in enumerate(group["sections"]):
                    subject = await db.scalar(
                        select(Subject).where(Subject.slug == section["subjectSlug"])
                    )
                    if subject is None:
                        raise ApiError(
                            400,
                            "INVALID_IMPORT",
                            f"Subject {section['subjectSlug']} was not found",
                        )
                    exam_section = ExamSection(
                        group_id=section_group.id,
                        subject_id=subject.id,
                        title_bn=section["titleBn"],
                        question_count=section.get("questionCount") or len(section["questions"]),
                        max_answerable_count=section.get("maxAnswerableCount"),
                        marks_per_question=_dec(section.get("marksPerQuestion", 1))
                        or Decimal("1.000"),
                        negative_mark=_dec(section.get("negativeMark", 0.25))
                        or Decimal("0.250"),
                        pass_mark=_dec(section.get("passMark")),
                        sort_order=section_index,
                    )
                    db.add(exam_section)
                    await db.flush()

                    for question in section["questions"]:
                        option_keys = [option["key"] for option in question["options"]]
                        if len(set(option_keys)) != len(option_keys):
                            raise ApiError(
                                400,
                                "INVALID_IMPORT",
                                f"Duplicate option keys in question {question['questionNo']}",
                            )
                        if question["correctKey"] not in option_keys:
                            raise ApiError(
                                400,
                                "INVALID_IMPORT",
                                f"correctKey is missing from options in question {question['questionNo']}",
                            )

                        chapter_id = None
                        chapter_name = question.get("chapterNameBn")
                        if chapter_name:
                            chapter = await db.scalar(
                                select(Chapter).where(
                                    Chapter.subject_id == subject.id,
                                    Chapter.name_bn == chapter_name,
                                )
                            )
                            if chapter is None:
                                raise ApiError(
                                    400,
                                    "INVALID_IMPORT",
                                    f"Chapter {chapter_name} was not found for subject {section['subjectSlug']}",
                                )
                            chapter_id = chapter.id

                        created_question = Question(
                            section_id=exam_section.id,
                            subject_id=subject.id,
                            chapter_id=chapter_id,
                            question_no=question["questionNo"],
                            body_text=question["bodyText"],
                            image_url=question.get("imageUrl"),
                            options_json=[
                                {
                                    "key": option["key"],
                                    "text": option["text"],
                                    "imageUrl": option.get("imageUrl")
                                    if option.get("imageUrl") is not None
                                    else None,
                                }
                                for option in question["options"]
                            ],
                            correct_key=question["correctKey"],
                            updated_at=utcnow(),
                        )
                        db.add(created_question)
                        await db.flush()

                        for solution_index, solution in enumerate(question.get("solutions") or []):
                            db.add(
                                QuestionSolution(
                                    question_id=created_question.id,
                                    method_type=solution.get("methodType", "STANDARD"),
                                    title_bn=solution["titleBn"],
                                    content_text=solution["contentText"],
                                    image_url=solution.get("imageUrl"),
                                    sort_order=solution_index,
                                    is_primary=solution.get("isPrimary")
                                    if solution.get("isPrimary") is not None
                                    else solution_index == 0,
                                    created_at=utcnow(),
                                    updated_at=utcnow(),
                                )
                            )

            attached_ids = [
                asset_by_url[url] for url in media_urls if url in asset_by_url
            ]
            if attached_ids:
                await db.execute(
                    update(MediaAsset)
                    .where(MediaAsset.id.in_(attached_ids))
                    .values(status="ATTACHED", attached_at=utcnow(), batch_id=batch_id)
                )

            batch_row = await db.get(ImportBatch, batch_id)
            assert batch_row is not None
            batch_row.status = "COMPLETED"
            batch_row.paper_id = paper.id
            batch_row.total_questions = question_count
            batch_row.updated_at = utcnow()
            paper_id = paper.id

        await write_audit_log(
            db,
            admin_user_id=actor["id"],
            action="BULK_IMPORT",
            target_type="ExamPaper",
            target_id=paper_id,
            after_json={
                "batchId": batch_id,
                "idempotencyKey": input_data["idempotencyKey"],
                "unitOrGroup": input_data["unitOrGroup"],
                "sessionLabel": input_data["sessionLabel"],
                "questionCount": question_count,
            },
            request=request,
        )
        return {
            "batchId": batch_id,
            "paperId": paper_id,
            "status": "COMPLETED",
            "replayed": False,
        }
    except Exception as error:
        await db.rollback()
        await _mark_batch_failed(db, batch_id, error)
        raise


async def list_import_batches(db: AsyncSession) -> list[dict]:
    rows = (
        await db.scalars(
            select(ImportBatch)
            .options(selectinload(ImportBatch.assets))
            .order_by(ImportBatch.created_at.desc())
            .limit(100)
        )
    ).all()
    return [
        {
            "id": row.id,
            "idempotencyKey": row.idempotency_key,
            "adminUserId": row.admin_user_id,
            "paperId": row.paper_id,
            "status": row.status,
            "totalQuestions": row.total_questions,
            "retryCount": row.retry_count,
            "errorLog": row.error_log,
            "createdAt": iso_z(row.created_at),
            "updatedAt": iso_z(row.updated_at),
            "_count": {"assets": len(row.assets)},
        }
        for row in rows
    ]
