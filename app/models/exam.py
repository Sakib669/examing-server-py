from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Numeric, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import AcademicGroup, PaperStatus, QuestionLanguage, SectionRuleType


class ExamPaper(Base):
    __tablename__ = "exam_papers"
    __table_args__ = (
        UniqueConstraint(
            "institution_id",
            "unit_or_group",
            "session_label",
            "shift_label",
            name="exam_papers_institution_id_unit_or_group_session_label_shif_key",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    unit_or_group = Column(Text, nullable=False)
    session_label = Column(Text, nullable=False)
    shift_label = Column(Text, nullable=False, default="Main")
    exam_stage = Column(Text, nullable=False, default="MAIN_MCQ")
    target_groups = Column(
        ARRAY(AcademicGroup), server_default=text("ARRAY['SCIENCE']::\"AcademicGroup\"[]")
    )
    language = Column(QuestionLanguage, nullable=False, default="BN")
    mcq_duration_minutes = Column(Integer, nullable=False)
    total_printed_questions = Column(Integer, nullable=False)
    max_answerable_questions = Column(Integer, nullable=False)
    total_mcq_marks = Column(Numeric(6, 3), nullable=False)
    overall_pass_mark = Column(Numeric(6, 3))
    second_timer_penalty = Column(Numeric(6, 3))
    admitted_second_timer_penalty = Column(Numeric(6, 3))
    has_written_part_skipped = Column(Boolean, nullable=False, default=False)
    source_note_bn = Column(Text)
    status = Column(PaperStatus, nullable=False, default="DRAFT")
    version = Column(Integer, nullable=False, default=1)
    updated_at = Column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None)
    )

    institution = relationship("Institution", back_populates="papers")
    section_groups = relationship(
        "ExamSectionGroup", back_populates="paper", order_by="ExamSectionGroup.sort_order"
    )


class ExamSectionGroup(Base):
    __tablename__ = "exam_section_groups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    paper_id = Column(Integer, ForeignKey("exam_papers.id", ondelete="CASCADE"), nullable=False)
    title_bn = Column(Text, nullable=False)
    applicant_stream = Column(AcademicGroup)
    rule_type = Column(SectionRuleType, nullable=False, default="MANDATORY")
    pick_count = Column(Integer)
    sort_order = Column(Integer, nullable=False, default=0)

    paper = relationship("ExamPaper", back_populates="section_groups")
    sections = relationship("ExamSection", back_populates="group", order_by="ExamSection.sort_order")


class ExamSection(Base):
    __tablename__ = "exam_sections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column(Integer, ForeignKey("exam_section_groups.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    title_bn = Column(Text, nullable=False)
    question_count = Column(Integer, nullable=False)
    max_answerable_count = Column(Integer)
    marks_per_question = Column(Numeric(6, 3), nullable=False, default=Decimal("1.000"))
    negative_mark = Column(Numeric(6, 3), nullable=False, default=Decimal("0.250"))
    pass_mark = Column(Numeric(6, 3))
    sort_order = Column(Integer, nullable=False, default=0)

    group = relationship("ExamSectionGroup", back_populates="sections")
    subject = relationship("Subject", back_populates="sections")
    questions = relationship("Question", back_populates="section", order_by="Question.question_no")
    passages = relationship("QuestionPassage", back_populates="section")
