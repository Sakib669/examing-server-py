from sqlalchemy import Column, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import ExamCategory, InstitutionType


class Institution(Base):
    __tablename__ = "institutions"
    __table_args__ = ()

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(Text, nullable=False, unique=True)
    short_code = Column(Text)
    logo_url = Column(Text)
    name_bn = Column(Text, nullable=False)
    name_en = Column(Text, nullable=False)
    category = Column(ExamCategory, nullable=False)
    institution_type = Column(InstitutionType, nullable=False, default="UNIVERSITY")

    papers = relationship("ExamPaper", back_populates="institution")
    joined_clusters = relationship(
        "ClusterMembership",
        back_populates="member_institution",
        foreign_keys="ClusterMembership.member_institution_id",
        order_by="ClusterMembership.from_session",
    )


class ClusterMembership(Base):
    __tablename__ = "cluster_memberships"
    __table_args__ = (
        UniqueConstraint("cluster_id", "member_institution_id", "from_session", name="cluster_memberships_cluster_id_member_institution_id_from_s_key"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    cluster_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    member_institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False)
    from_session = Column(Text, nullable=False)
    to_session = Column(Text)

    cluster = relationship("Institution", foreign_keys=[cluster_id])
    member_institution = relationship(
        "Institution", back_populates="joined_clusters", foreign_keys=[member_institution_id]
    )
