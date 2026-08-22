"""审计路由（仅 admin）。"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.repositories.audit import list_audit
from app.repositories.db import get_db
from app.web.schemas import AuditOut
from app.web.security import require_admin

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("", response_model=list[AuditOut])
def get_audit(_admin=Depends(require_admin), db: Session = Depends(get_db)) -> list[AuditOut]:
    return [AuditOut.model_validate(a) for a in list_audit(db)]
