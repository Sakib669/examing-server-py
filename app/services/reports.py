from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, iso_z
from app.models.question import Question
from app.models.report import QuestionReport


async def create_report(db: AsyncSession, input_data: dict) -> dict:
    question = await db.get(Question, input_data["questionId"])
    if question is None:
        raise ApiError(404, "QUESTION_NOT_FOUND", "Question was not found")
    note = input_data.get("note")
    report = QuestionReport(
        question_id=input_data["questionId"],
        issue_type=input_data["issueType"],
        note=note if note else None,
        status="OPEN",
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return {
        "id": report.id,
        "questionId": report.question_id,
        "issueType": report.issue_type,
        "status": report.status,
        "createdAt": iso_z(report.created_at),
    }
