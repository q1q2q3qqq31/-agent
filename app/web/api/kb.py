"""知识库管理路由（变更操作仅 admin）。"""
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.ingest import import_files, ingest_book, kb_delete, kb_list
from app.repositories.audit import add_audit
from app.repositories.db import get_db
from app.web.schemas import KBSource
from app.web.security import require_admin

router = APIRouter(prefix="/api/kb", tags=["kb"])


@router.get("", response_model=list[KBSource])
def list_kb(_user=Depends(require_admin)) -> list[KBSource]:
    return [KBSource(source=s, count=c) for s, c in kb_list().items()]


@router.post("/import")
async def import_kb(
    file: UploadFile = File(...),
    admin=Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    if not (file.filename or "").lower().endswith((".txt", ".md")):
        raise AppError("仅支持 .txt / .md 文件", code="bad_extension")
    tmp = Path(tempfile.gettempdir()) / f"pdc_import_{file.filename}"
    tmp.write_bytes(await file.read())
    try:
        n = import_files([str(tmp)])
    finally:
        tmp.unlink(missing_ok=True)
    add_audit(db, user_id=admin.id, username=admin.username, action="kb.import", detail=file.filename or "")
    return {"imported": n}


@router.delete("/{source}")
def delete_kb(source: str, admin=Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    n = kb_delete(source)
    add_audit(db, user_id=admin.id, username=admin.username, action="kb.delete", detail=source)
    return {"deleted": n}


@router.post("/rebuild")
def rebuild_kb(admin=Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    ingest_book()
    add_audit(db, user_id=admin.id, username=admin.username, action="kb.rebuild", detail="全量重建")
    return {"status": "ok"}
