from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import ImportBatchStatus, MediaAssetStatus


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    idempotency_key = Column(Text, nullable=False, unique=True)
    admin_user_id = Column(Integer, nullable=False)
    paper_id = Column(Integer)
    status = Column(ImportBatchStatus, nullable=False, default="PENDING")
    total_questions = Column(Integer, nullable=False, default=0)
    retry_count = Column(Integer, nullable=False, default=0)
    error_log = Column(Text)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow)

    assets = relationship("MediaAsset", back_populates="batch")


class MediaAsset(Base):
    __tablename__ = "media_assets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sha256_hash = Column(Text, nullable=False, unique=True)
    url = Column(Text, nullable=False)
    storage_key = Column(Text, nullable=False)
    batch_id = Column(Integer, ForeignKey("import_batches.id", ondelete="SET NULL"))
    status = Column(MediaAssetStatus, nullable=False, default="PENDING")
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    attached_at = Column(DateTime)

    batch = relationship("ImportBatch", back_populates="assets")
