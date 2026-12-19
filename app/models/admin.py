from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.base import Base
from app.models.enums import AdminRole, AuditAction


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AdminUser(Base):
    __tablename__ = "admin_users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(Text, nullable=False, unique=True)
    name = Column(Text, nullable=False)
    password_hash = Column(Text, nullable=False)
    role = Column(AdminRole, nullable=False, default="VIEWER")
    can_read = Column(Boolean, nullable=False, default=True)
    can_write = Column(Boolean, nullable=False, default=False)
    can_delete = Column(Boolean, nullable=False, default=False)
    is_suspended = Column(Boolean, nullable=False, default=False)
    session_version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow)

    audit_logs = relationship("AdminAuditLog", back_populates="admin_user")


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    admin_user_id = Column(Integer, ForeignKey("admin_users.id", ondelete="SET NULL"))
    action = Column(AuditAction, nullable=False)
    target_type = Column(Text)
    target_id = Column(Integer)
    before_json = Column(JSONB)
    after_json = Column(JSONB)
    ip_address = Column(Text)
    approx_location = Column(Text)
    user_agent = Column(Text)
    device_label = Column(Text)
    created_at = Column(DateTime, nullable=False, default=_utcnow)

    admin_user = relationship("AdminUser", back_populates="audit_logs")
