from sqlalchemy import Column, ForeignKey, Integer, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import AcademicGroup


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(Text, nullable=False, unique=True)
    name_bn = Column(Text, nullable=False)
    name_en = Column(Text, nullable=False)
    applicable_groups = Column(
        ARRAY(AcademicGroup), server_default=text("ARRAY['SCIENCE']::\"AcademicGroup\"[]")
    )

    chapters = relationship("Chapter", back_populates="subject")
    sections = relationship("ExamSection", back_populates="subject")
    questions = relationship("Question", back_populates="subject")


class Chapter(Base):
    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("subject_id", "order_no", name="chapters_subject_id_order_no_key"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    name_bn = Column(Text, nullable=False)
    order_no = Column(Integer, nullable=False, default=0)

    subject = relationship("Subject", back_populates="chapters")
    questions = relationship("Question", back_populates="chapter")
