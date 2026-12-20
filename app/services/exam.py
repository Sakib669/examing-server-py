import math
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.cursor import decode_offset_cursor, encode_offset_cursor
from app.core.errors import ApiError, dec_str
from app.core.redis import get_redis
from app.core.security import random_hex, sha256_hex, sign_payload, verify_signed_payload
from app.models.exam import ExamPaper, ExamSection, ExamSectionGroup
from app.models.institution import Institution
from app.models.question import Question, QuestionPassage, QuestionSolution
from app.services.stats import increment_exams_completed

ACADEMIC_GROUPS = ("SCIENCE", "HUMANITIES", "BUSINESS_STUDIES", "INTERDISCIPLINARY")
CANDIDATE_TYPES = ("FIRST_TIMER", "SECOND_TIMER", "ADMITTED_SECOND_TIMER")
NO_SECOND_TIMER_SLUGS = frozenset({"du", "buet", "ruet", "kuet", "cuet", "ckruet", "jnu"})


def decimal_to_thousandths(value: Any) -> int:
    if value is None:
        return 0
    return round(float(value) * 1000)


def from_thousandths(thousandths: int) -> float:
    return thousandths / 1000


def parse_options(options_json: Any) -> list[dict]:
    if not isinstance(options_json, list):
        return []
    options: list[dict] = []
    for raw in options_json:
        if not isinstance(raw, dict):
            continue
        if not isinstance(raw.get("key"), str) or not isinstance(raw.get("text"), str):
            continue
        options.append(
            {
                "key": raw["key"],
                "text": raw["text"],
                "imageUrl": raw["imageUrl"] if isinstance(raw.get("imageUrl"), str) else None,
            }
        )
    return options


def map_passage(passage: QuestionPassage | None) -> dict | None:
    if passage is None:
        return None
    return {
        "id": passage.id,
        "titleBn": passage.title_bn,
        "contentText": passage.content_text,
        "imageUrl": passage.image_url,
    }


def map_solution(solution: QuestionSolution) -> dict:
    return {
        "id": solution.id,
        "methodType": solution.method_type,
        "titleBn": solution.title_bn,
        "contentText": solution.content_text,
        "imageUrl": solution.image_url,
        "sortOrder": solution.sort_order,
        "isPrimary": solution.is_primary,
    }


def institution_brief(inst: Institution) -> dict:
    return {
        "slug": inst.slug,
        "shortCode": inst.short_code,
        "logoUrl": inst.logo_url,
        "nameBn": inst.name_bn,
        "nameEn": inst.name_en,
    }


def _paper_options():
    return (
        selectinload(ExamPaper.institution),
        selectinload(ExamPaper.section_groups)
        .selectinload(ExamSectionGroup.sections)
        .selectinload(ExamSection.subject),
        selectinload(ExamPaper.section_groups)
        .selectinload(ExamSectionGroup.sections)
        .selectinload(ExamSection.questions)
        .selectinload(Question.passage),
        selectinload(ExamPaper.section_groups)
        .selectinload(ExamSectionGroup.sections)
        .selectinload(ExamSection.questions)
        .selectinload(Question.solutions),
    )


async def start_attempt(db: AsyncSession, paper_id: int, input_data: dict) -> dict:
    paper = await db.scalar(
        select(ExamPaper).options(*_paper_options()).where(ExamPaper.id == paper_id)
    )
    if paper is None or paper.status != "PUBLISHED":
        raise ApiError(404, "PAPER_NOT_FOUND", "Paper was not found")

    requested_stream = input_data.get("applicantStream")
    target_groups = list(paper.target_groups or [])
    applicant_stream = requested_stream or (target_groups[0] if target_groups else "SCIENCE")
    candidate_type = input_data.get("candidateType") or "FIRST_TIMER"
    if paper.institution.slug in NO_SECOND_TIMER_SLUGS and candidate_type != "FIRST_TIMER":
        raise ApiError(
            400,
            "SECOND_TIMER_NOT_ALLOWED",
            "এই বিশ্ববিদ্যালয়ে দ্বিতীয়বার পরীক্ষা দেওয়ার সুযোগ নেই।",
        )

    visible_groups = [
        group
        for group in paper.section_groups
        if group.applicant_stream is None or group.applicant_stream == applicant_stream
    ]
    if not visible_groups:
        raise ApiError(400, "NO_STREAM_SECTIONS", "No sections are available for this stream")

    visible_sections = [section for group in visible_groups for section in group.sections]
    visible_section_ids = {section.id for section in visible_sections}
    requested_ids = list(input_data.get("selectedSectionIds") or [])

    if len(set(requested_ids)) != len(requested_ids):
        raise ApiError(400, "INVALID_SELECTION", "Duplicate section selection")
    for section_id in requested_ids:
        if section_id not in visible_section_ids:
            raise ApiError(400, "INVALID_SELECTION", "Section selection is invalid for this paper")
    selected = set(requested_ids)

    for group in visible_groups:
        if group.rule_type == "MANDATORY":
            if any(section.id not in selected for section in group.sections):
                raise ApiError(
                    400, "INVALID_SELECTION", f"All sections in {group.title_bn} are required"
                )
        else:
            pick_count = group.pick_count if group.pick_count is not None else 1
            chosen = sum(1 for section in group.sections if section.id in selected)
            if chosen != pick_count:
                raise ApiError(
                    400,
                    "INVALID_SELECTION",
                    f"Choose exactly {pick_count} section(s) in {group.title_bn}",
                )

    locked_sections: list[dict] = []
    response_sections: list[dict] = []
    for group in visible_groups:
        for section in group.sections:
            if section.id not in selected:
                continue
            question_ids = [question.id for question in section.questions]
            locked_sections.append({"sectionId": section.id, "questionIds": question_ids})
            response_sections.append(
                {
                    "id": section.id,
                    "groupId": group.id,
                    "groupTitleBn": group.title_bn,
                    "titleBn": section.title_bn,
                    "subjectNameBn": section.subject.name_bn,
                    "questionCount": section.question_count,
                    "maxAnswerableCount": section.max_answerable_count,
                    "marksPerQuestion": dec_str(section.marks_per_question),
                    "negativeMark": dec_str(section.negative_mark),
                    "passMark": dec_str(section.pass_mark) if section.pass_mark is not None else None,
                    "questions": [
                        {
                            "id": question.id,
                            "questionNo": question.question_no,
                            "bodyText": question.body_text,
                            "imageUrl": question.image_url,
                            "options": parse_options(question.options_json),
                            "passage": map_passage(question.passage),
                        }
                        for question in section.questions
                    ],
                }
            )

    total_served = sum(len(section["questions"]) for section in response_sections)
    if total_served == 0:
        raise ApiError(400, "NO_QUESTIONS", "This paper has no published questions yet")

    started_at = int(time.time() * 1000)
    expires_at = started_at + paper.mcq_duration_minutes * 60_000 + 15_000
    shuffle_seed = random_hex(8)
    token_payload = {
        "v": 1,
        "paperId": paper.id,
        "startedAt": started_at,
        "expiresAt": expires_at,
        "shuffleSeed": shuffle_seed,
        "applicantStream": applicant_stream,
        "candidateType": candidate_type,
        "lockedSections": locked_sections,
    }
    token = sign_payload(token_payload, settings.exam_hmac_secret)

    return {
        "paper": {
            "id": paper.id,
            "unitOrGroup": paper.unit_or_group,
            "sessionLabel": paper.session_label,
            "shiftLabel": paper.shift_label,
            "examStage": paper.exam_stage,
            "targetGroups": target_groups,
            "language": paper.language,
            "mcqDurationMinutes": paper.mcq_duration_minutes,
            "totalPrintedQuestions": paper.total_printed_questions,
            "maxAnswerableQuestions": paper.max_answerable_questions,
            "totalMcqMarks": dec_str(paper.total_mcq_marks),
            "overallPassMark": dec_str(paper.overall_pass_mark)
            if paper.overall_pass_mark is not None
            else None,
            "secondTimerPenalty": dec_str(paper.second_timer_penalty)
            if paper.second_timer_penalty is not None
            else None,
            "admittedSecondTimerPenalty": dec_str(paper.admitted_second_timer_penalty)
            if paper.admitted_second_timer_penalty is not None
            else None,
            "hasWrittenPartSkipped": paper.has_written_part_skipped,
            "sourceNoteBn": paper.source_note_bn,
            "institution": institution_brief(paper.institution),
        },
        "attempt": {
            "token": token,
            "startedAt": started_at,
            "expiresAt": expires_at,
            "serverNow": started_at,
            "timeLimitSeconds": paper.mcq_duration_minutes * 60,
            "shuffleSeed": shuffle_seed,
            "applicantStream": applicant_stream,
            "candidateType": candidate_type,
        },
        "sections": response_sections,
    }


def _is_attempt_payload(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    locked = value.get("lockedSections")
    return (
        value.get("v") == 1
        and isinstance(value.get("paperId"), int)
        and not isinstance(value.get("paperId"), bool)
        and isinstance(value.get("startedAt"), (int, float))
        and isinstance(value.get("expiresAt"), (int, float))
        and isinstance(value.get("shuffleSeed"), str)
        and isinstance(value.get("applicantStream"), str)
        and isinstance(value.get("candidateType"), str)
        and isinstance(locked, list)
        and all(
            isinstance(section, dict)
            and isinstance(section.get("sectionId"), int)
            and isinstance(section.get("questionIds"), list)
            and all(isinstance(qid, int) and not isinstance(qid, bool) for qid in section["questionIds"])
            for section in locked
        )
    )


async def submit_attempt(db: AsyncSession, paper_id: int, input_data: dict) -> dict:
    token = input_data["token"]
    decoded = verify_signed_payload(token, settings.exam_hmac_secret)
    if not _is_attempt_payload(decoded) or decoded["paperId"] != paper_id:
        raise ApiError(400, "INVALID_TOKEN", "Exam token is invalid")
    payload = decoded
    now = int(time.time() * 1000)
    if now > payload["expiresAt"]:
        raise ApiError(400, "TOKEN_EXPIRED", "Exam time is over")

    served_question_ids = {
        qid for section in payload["lockedSections"] for qid in section["questionIds"]
    }
    answer_map: dict[int, str] = {}
    for answer in input_data.get("answers") or []:
        question_id = answer["questionId"]
        if question_id not in served_question_ids:
            raise ApiError(400, "INVALID_ANSWER", "Answer refers to a question outside this attempt")
        key = (answer.get("selectedKey") or "").strip()
        if key:
            answer_map[question_id] = key
        else:
            answer_map.pop(question_id, None)

    paper = await db.scalar(
        select(ExamPaper).options(*_paper_options()).where(ExamPaper.id == paper_id)
    )
    if paper is None:
        raise ApiError(404, "PAPER_NOT_FOUND", "Paper was not found")

    section_meta: dict[int, tuple[str, ExamSection]] = {}
    for group in paper.section_groups:
        for section in group.sections:
            section_meta[section.id] = (group.title_bn, section)

    served_sections: list[dict] = []
    for locked in payload["lockedSections"]:
        meta = section_meta.get(locked["sectionId"])
        if meta is None:
            continue
        group_title_bn, section = meta
        served_sections.append(
            {
                "locked": locked,
                "groupTitleBn": group_title_bn,
                "section": section,
                "questionMap": {question.id: question for question in section.questions},
            }
        )

    for question_id, selected_key in answer_map.items():
        question = None
        for item in served_sections:
            question = item["questionMap"].get(question_id)
            if question is not None:
                break
        if question is None:
            continue
        option_keys = [option["key"] for option in parse_options(question.options_json)]
        if selected_key not in option_keys:
            raise ApiError(400, "INVALID_ANSWER", "Selected option key is invalid")

    paper_answer_cap = paper.max_answerable_questions
    paper_answered = 0
    total_correct = 0
    total_wrong = 0
    total_unanswered = 0
    total_ignored = 0
    total_served = 0
    raw_score_thousandths = 0
    sections: list[dict] = []

    for item in served_sections:
        locked = item["locked"]
        section: ExamSection = item["section"]
        question_map = item["questionMap"]
        marks_thousandths = decimal_to_thousandths(section.marks_per_question)
        negative_thousandths = decimal_to_thousandths(section.negative_mark)
        section_cap = section.max_answerable_count if section.max_answerable_count is not None else math.inf
        section_answered = 0
        section_score = 0
        section_correct = 0
        section_wrong = 0
        section_unanswered = 0
        section_ignored = 0
        question_results: list[dict] = []

        for question_id in locked["questionIds"]:
            question = question_map.get(question_id)
            if question is None:
                continue
            total_served += 1
            selected_key = answer_map.get(question_id)
            delta = 0
            if not selected_key:
                status = "unanswered"
                section_unanswered += 1
                total_unanswered += 1
            elif section_answered >= section_cap or paper_answered >= paper_answer_cap:
                status = "ignored"
                section_ignored += 1
                total_ignored += 1
            else:
                section_answered += 1
                paper_answered += 1
                if selected_key == question.correct_key:
                    status = "correct"
                    delta = marks_thousandths
                    section_correct += 1
                    total_correct += 1
                else:
                    status = "wrong"
                    delta = -negative_thousandths
                    section_wrong += 1
                    total_wrong += 1
                section_score += delta
                raw_score_thousandths += delta

            question_results.append(
                {
                    "questionId": question.id,
                    "questionNo": question.question_no,
                    "bodyText": question.body_text,
                    "imageUrl": question.image_url,
                    "options": parse_options(question.options_json),
                    "passage": map_passage(question.passage),
                    "selectedKey": selected_key,
                    "correctKey": question.correct_key,
                    "status": status,
                    "marksAwarded": from_thousandths(delta),
                    "solutions": [map_solution(solution) for solution in question.solutions],
                }
            )

        pass_mark_thousandths = (
            decimal_to_thousandths(section.pass_mark) if section.pass_mark is not None else None
        )
        sections.append(
            {
                "sectionId": section.id,
                "titleBn": section.title_bn,
                "subjectNameBn": section.subject.name_bn,
                "groupTitleBn": item["groupTitleBn"],
                "questionCount": len(question_results),
                "maxAnswerableCount": section.max_answerable_count,
                "marksPerQuestion": dec_str(section.marks_per_question),
                "negativeMark": dec_str(section.negative_mark),
                "passMark": dec_str(section.pass_mark) if section.pass_mark is not None else None,
                "correct": section_correct,
                "wrong": section_wrong,
                "unanswered": section_unanswered,
                "ignored": section_ignored,
                "score": from_thousandths(section_score),
                "passedSection": None
                if pass_mark_thousandths is None
                else section_score >= pass_mark_thousandths,
                "questions": question_results,
            }
        )

    penalty_thousandths = 0
    if payload["candidateType"] == "SECOND_TIMER":
        penalty_thousandths = decimal_to_thousandths(paper.second_timer_penalty)
    elif payload["candidateType"] == "ADMITTED_SECOND_TIMER":
        penalty_thousandths = decimal_to_thousandths(paper.admitted_second_timer_penalty)

    net_thousandths = raw_score_thousandths - penalty_thousandths
    total_marks_thousandths = decimal_to_thousandths(paper.total_mcq_marks)
    overall_pass_thousandths = (
        decimal_to_thousandths(paper.overall_pass_mark)
        if paper.overall_pass_mark is not None
        else None
    )

    token_hash = sha256_hex(token)
    redis = get_redis()
    lock_acquired = await redis.set(
        f"examing:used:{token_hash}",
        "1",
        exat=math.floor(payload["expiresAt"] / 1000) + 60,
        nx=True,
    )
    if lock_acquired is None:
        raise ApiError(409, "ALREADY_SUBMITTED", "This attempt was already submitted")

    try:
        await increment_exams_completed()
    except Exception:
        pass

    # JS Math.round rounds half toward +infinity; use floor(x + 0.5) to match.
    percentage = (
        math.floor((net_thousandths / total_marks_thousandths) * 10000 + 0.5) / 100
        if total_marks_thousandths > 0
        else 0
    )

    return {
        "paper": {
            "id": paper.id,
            "unitOrGroup": paper.unit_or_group,
            "sessionLabel": paper.session_label,
            "shiftLabel": paper.shift_label,
            "mcqDurationMinutes": paper.mcq_duration_minutes,
            "totalMcqMarks": dec_str(paper.total_mcq_marks),
            "overallPassMark": dec_str(paper.overall_pass_mark)
            if paper.overall_pass_mark is not None
            else None,
            "institution": institution_brief(paper.institution),
        },
        "applicantStream": payload["applicantStream"],
        "candidateType": payload["candidateType"],
        "startedAt": payload["startedAt"],
        "expiresAt": payload["expiresAt"],
        "submittedAt": now,
        "summary": {
            "correct": total_correct,
            "wrong": total_wrong,
            "unanswered": total_unanswered,
            "ignored": total_ignored,
            "answered": total_correct + total_wrong,
            "totalServed": total_served,
            "rawScore": from_thousandths(raw_score_thousandths),
            "penalty": from_thousandths(penalty_thousandths),
            "netScore": from_thousandths(net_thousandths),
            "totalMcqMarks": from_thousandths(total_marks_thousandths),
            "overallPassMark": None
            if overall_pass_thousandths is None
            else from_thousandths(overall_pass_thousandths),
            "passed": None
            if overall_pass_thousandths is None
            else net_thousandths >= overall_pass_thousandths,
            "percentage": percentage,
        },
        "sections": sections,
    }


async def get_practice_page(
    db: AsyncSession,
    paper_id: int,
    *,
    cursor: str | None = None,
    limit: int = 10,
    section_id: int | None = None,
) -> dict:
    offset = decode_offset_cursor(cursor)
    paper = await db.scalar(
        select(ExamPaper).options(*_paper_options()).where(ExamPaper.id == paper_id)
    )
    if paper is None or paper.status != "PUBLISHED":
        raise ApiError(404, "PAPER_NOT_FOUND", "Paper was not found")

    flattened: list[dict] = []
    for group in paper.section_groups:
        for section in group.sections:
            if section_id is not None and section.id != section_id:
                continue
            for question in section.questions:
                flattened.append(
                    {
                        "id": question.id,
                        "questionNo": question.question_no,
                        "bodyText": question.body_text,
                        "imageUrl": question.image_url,
                        "options": parse_options(question.options_json),
                        "correctKey": question.correct_key,
                        "passage": map_passage(question.passage),
                        "solutions": [map_solution(solution) for solution in question.solutions],
                        "section": {
                            "id": section.id,
                            "titleBn": section.title_bn,
                            "groupTitleBn": group.title_bn,
                            "subjectNameBn": section.subject.name_bn,
                            "marksPerQuestion": dec_str(section.marks_per_question),
                            "negativeMark": dec_str(section.negative_mark),
                        },
                    }
                )

    page = flattened[offset : offset + limit]
    next_cursor = (
        encode_offset_cursor(offset + limit) if offset + limit < len(flattened) else None
    )
    return {
        "paper": {
            "id": paper.id,
            "unitOrGroup": paper.unit_or_group,
            "sessionLabel": paper.session_label,
            "shiftLabel": paper.shift_label,
            "examStage": paper.exam_stage,
            "language": paper.language,
            "mcqDurationMinutes": paper.mcq_duration_minutes,
            "totalMcqMarks": dec_str(paper.total_mcq_marks),
            "sourceNoteBn": paper.source_note_bn,
            "institution": institution_brief(paper.institution),
        },
        "totalQuestions": len(flattened),
        "items": page,
        "nextCursor": next_cursor,
    }
