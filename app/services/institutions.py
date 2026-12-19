from functools import cmp_to_key

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cursor import decode_offset_cursor, encode_offset_cursor
from app.core.errors import ApiError, dec_str
from app.models.exam import ExamPaper, ExamSection, ExamSectionGroup
from app.models.institution import ClusterMembership, Institution
from app.models.question import Question


def institution_brief(inst: Institution) -> dict:
    return {
        "slug": inst.slug,
        "shortCode": inst.short_code,
        "logoUrl": inst.logo_url,
        "nameBn": inst.name_bn,
        "nameEn": inst.name_en,
    }


def paper_summary(paper: ExamPaper, via_cluster: dict | None) -> dict:
    return {
        "id": paper.id,
        "unitOrGroup": paper.unit_or_group,
        "sessionLabel": paper.session_label,
        "shiftLabel": paper.shift_label,
        "examStage": paper.exam_stage,
        "targetGroups": list(paper.target_groups or ["SCIENCE"]),
        "language": paper.language,
        "mcqDurationMinutes": paper.mcq_duration_minutes,
        "totalPrintedQuestions": paper.total_printed_questions,
        "maxAnswerableQuestions": paper.max_answerable_questions,
        "totalMcqMarks": dec_str(paper.total_mcq_marks),
        "overallPassMark": dec_str(paper.overall_pass_mark),
        "secondTimerPenalty": dec_str(paper.second_timer_penalty),
        "admittedSecondTimerPenalty": dec_str(paper.admitted_second_timer_penalty),
        "hasWrittenPartSkipped": paper.has_written_part_skipped,
        "sourceNoteBn": paper.source_note_bn,
        "institution": institution_brief(paper.institution),
        "viaCluster": via_cluster,
    }


async def list_institution_cards(db: AsyncSession, category: str | None = None) -> list[dict]:
    query = select(Institution).options(selectinload(Institution.papers))
    if category:
        query = query.where(Institution.category == category)
    rows = (await db.scalars(query)).all()
    cards = []
    for row in rows:
        sessions = sorted(
            paper.session_label for paper in row.papers if paper.status == "PUBLISHED"
        )
        cards.append(
            {
                "id": row.id,
                "slug": row.slug,
                "shortCode": row.short_code,
                "logoUrl": row.logo_url,
                "nameBn": row.name_bn,
                "nameEn": row.name_en,
                "category": row.category,
                "institutionType": row.institution_type,
                "paperCount": len(sessions),
                "firstSession": sessions[0] if sessions else None,
                "lastSession": sessions[-1] if sessions else None,
            }
        )
    cards.sort(key=lambda card: (-card["paperCount"], card["id"]))
    return cards


def _compare_papers(a: dict, b: dict) -> int:
    if a["sessionLabel"] != b["sessionLabel"]:
        return -1 if a["sessionLabel"] > b["sessionLabel"] else 1
    if a["shiftLabel"] != b["shiftLabel"]:
        return -1 if a["shiftLabel"] < b["shiftLabel"] else 1
    if a["unitOrGroup"] != b["unitOrGroup"]:
        return -1 if a["unitOrGroup"] < b["unitOrGroup"] else 1
    return a["id"] - b["id"]


async def get_institution_timeline(
    db: AsyncSession,
    slug: str,
    cursor: str | None = None,
    limit: int = 20,
) -> dict | None:
    limit = min(max(limit, 1), 50)
    offset = decode_offset_cursor(cursor)

    institution = await db.scalar(
        select(Institution)
        .options(selectinload(Institution.joined_clusters).selectinload(ClusterMembership.cluster))
        .where(Institution.slug == slug)
    )
    if institution is None:
        return None

    papers_by_id: dict[int, dict] = {}
    own_papers = (
        await db.scalars(
            select(ExamPaper)
            .options(selectinload(ExamPaper.institution))
            .where(ExamPaper.institution_id == institution.id, ExamPaper.status == "PUBLISHED")
        )
    ).all()
    for row in own_papers:
        papers_by_id[row.id] = paper_summary(row, None)

    for membership in institution.joined_clusters:
        query = (
            select(ExamPaper)
            .options(selectinload(ExamPaper.institution))
            .where(
                ExamPaper.institution_id == membership.cluster_id,
                ExamPaper.status == "PUBLISHED",
                ExamPaper.session_label >= membership.from_session,
            )
        )
        if membership.to_session:
            query = query.where(ExamPaper.session_label <= membership.to_session)
        rows = (await db.scalars(query)).all()
        via_cluster = {
            "slug": membership.cluster.slug,
            "nameBn": membership.cluster.name_bn,
            "fromSession": membership.from_session,
            "toSession": membership.to_session,
        }
        for row in rows:
            if row.id in papers_by_id:
                continue
            papers_by_id[row.id] = paper_summary(row, via_cluster)

    sorted_papers = sorted(papers_by_id.values(), key=cmp_to_key(_compare_papers))
    page = sorted_papers[offset : offset + limit]
    next_cursor = (
        encode_offset_cursor(offset + limit) if offset + limit < len(sorted_papers) else None
    )

    return {
        "institution": {
            "id": institution.id,
            "slug": institution.slug,
            "shortCode": institution.short_code,
            "logoUrl": institution.logo_url,
            "nameBn": institution.name_bn,
            "nameEn": institution.name_en,
            "category": institution.category,
            "institutionType": institution.institution_type,
        },
        "memberships": [
            {
                "clusterSlug": membership.cluster.slug,
                "clusterNameBn": membership.cluster.name_bn,
                "fromSession": membership.from_session,
                "toSession": membership.to_session,
            }
            for membership in institution.joined_clusters
        ],
        "papers": page,
        "nextCursor": next_cursor,
        "total": len(sorted_papers),
    }


async def get_paper_meta(db: AsyncSession, paper_id: int) -> dict:
    paper = await db.scalar(
        select(ExamPaper)
        .options(
            selectinload(ExamPaper.institution),
            selectinload(ExamPaper.section_groups)
            .selectinload(ExamSectionGroup.sections)
            .selectinload(ExamSection.subject),
        )
        .where(ExamPaper.id == paper_id)
    )
    if paper is None or paper.status != "PUBLISHED":
        raise ApiError(404, "PAPER_NOT_FOUND", "Paper was not found")

    section_ids = [
        section.id for group in paper.section_groups for section in group.sections
    ]
    counts: dict[int, int] = {}
    if section_ids:
        rows = await db.execute(
            select(Question.section_id, func.count(Question.id))
            .where(Question.section_id.in_(section_ids))
            .group_by(Question.section_id)
        )
        counts = {section_id: count for section_id, count in rows.all()}

    return {
        "paper": {
            "id": paper.id,
            "unitOrGroup": paper.unit_or_group,
            "sessionLabel": paper.session_label,
            "shiftLabel": paper.shift_label,
            "examStage": paper.exam_stage,
            "targetGroups": list(paper.target_groups or ["SCIENCE"]),
            "language": paper.language,
            "mcqDurationMinutes": paper.mcq_duration_minutes,
            "totalPrintedQuestions": paper.total_printed_questions,
            "maxAnswerableQuestions": paper.max_answerable_questions,
            "totalMcqMarks": dec_str(paper.total_mcq_marks),
            "overallPassMark": dec_str(paper.overall_pass_mark),
            "secondTimerPenalty": dec_str(paper.second_timer_penalty),
            "admittedSecondTimerPenalty": dec_str(paper.admitted_second_timer_penalty),
            "hasWrittenPartSkipped": paper.has_written_part_skipped,
            "sourceNoteBn": paper.source_note_bn,
            "institution": institution_brief(paper.institution),
        },
        "sectionGroups": [
            {
                "id": group.id,
                "titleBn": group.title_bn,
                "applicantStream": group.applicant_stream,
                "ruleType": group.rule_type,
                "pickCount": group.pick_count,
                "sections": [
                    {
                        "id": section.id,
                        "titleBn": section.title_bn,
                        "subjectNameBn": section.subject.name_bn,
                        "questionCount": counts.get(section.id, 0),
                        "maxAnswerableCount": section.max_answerable_count,
                        "marksPerQuestion": dec_str(section.marks_per_question),
                        "negativeMark": dec_str(section.negative_mark),
                        "passMark": dec_str(section.pass_mark),
                    }
                    for section in group.sections
                ],
            }
            for group in paper.section_groups
        ],
    }
