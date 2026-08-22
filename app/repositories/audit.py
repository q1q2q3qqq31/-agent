"""审计日志仓储。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.repositories.db import AuditLog


def add_audit(
    db: Session,
    *,
    user_id: int | None = None,
    username: str = "",
    action: str,
    detail: str = "",
    ip: str = "",
) -> AuditLog:
    log = AuditLog(user_id=user_id, username=username, action=action, detail=detail, ip=ip)
    db.add(log)
    db.commit()
    return log


def list_audit(db: Session, limit: int = 200) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)))
