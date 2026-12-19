from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import ReportIssueType, ReportStatus


class QuestionReport(Base):
    __tablename__ = "question_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    issue_type = Column(ReportIssueType, nullable=False)
    note = Column(Text)
    status = Column(ReportStatus, nullable=False, default="OPEN")
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    question = relationship("Question", back_populates="reports")
