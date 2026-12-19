from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import SolutionMethodType


class QuestionPassage(Base):
    __tablename__ = "question_passages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    section_id = Column(Integer, ForeignKey("exam_sections.id", ondelete="CASCADE"), nullable=False)
    title_bn = Column(Text)
    content_text = Column(Text, nullable=False)
    image_url = Column(Text)
    sort_order = Column(Integer, nullable=False, default=0)

    section = relationship("ExamSection", back_populates="passages")
    questions = relationship("Question", back_populates="passage")


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("section_id", "question_no", name="questions_section_id_question_no_key"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    section_id = Column(Integer, ForeignKey("exam_sections.id", ondelete="CASCADE"), nullable=False)
    passage_id = Column(Integer, ForeignKey("question_passages.id", ondelete="SET NULL"))
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    chapter_id = Column(Integer, ForeignKey("chapters.id", ondelete="SET NULL"))
    question_no = Column(Integer, nullable=False)
    body_text = Column(Text, nullable=False)
    image_url = Column(Text)
    options_json = Column(JSONB, nullable=False)
    correct_key = Column(Text, nullable=False)
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    section = relationship("ExamSection", back_populates="questions")
    passage = relationship("QuestionPassage", back_populates="questions")
    subject = relationship("Subject", back_populates="questions")
    chapter = relationship("Chapter", back_populates="questions")
    solutions = relationship("QuestionSolution", back_populates="question", order_by="QuestionSolution.sort_order")
    reports = relationship("QuestionReport", back_populates="question")
    revisions = relationship("QuestionRevision", back_populates="question")


class QuestionSolution(Base):
    __tablename__ = "question_solutions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    method_type = Column(SolutionMethodType, nullable=False, default="STANDARD")
    title_bn = Column(Text, nullable=False)
    content_text = Column(Text, nullable=False)
    image_url = Column(Text)
    sort_order = Column(Integer, nullable=False, default=0)
    is_primary = Column(Boolean, nullable=False, default=False)
    created_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    question = relationship("Question", back_populates="solutions")


class QuestionRevision(Base):
    __tablename__ = "question_revisions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    question_id = Column(Integer, ForeignKey("questions.id", ondelete="CASCADE"), nullable=False)
    prev_body_text = Column(Text, nullable=False)
    prev_correct_key = Column(Text, nullable=False)
    prev_solutions_json = Column(JSONB)
    edit_reason = Column(Text)
    edited_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    question = relationship("Question", back_populates="revisions")
