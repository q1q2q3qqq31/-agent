"""会话路由。"""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.repositories import conversations as conv_repo
from app.repositories.db import get_db
from app.web.schemas import ConversationOut, MessageOut
from app.web.security import get_current_user

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
def list_convs(user=Depends(get_current_user), db: Session = Depends(get_db)) -> list[ConversationOut]:
    return [ConversationOut.model_validate(c) for c in conv_repo.list_conversations(db, user.id)]


@router.get("/{conv_id}", response_model=list[MessageOut])
def get_conv(conv_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)) -> list[MessageOut]:
    conv = conv_repo.get_conversation(db, conv_id, user.id)
    if conv is None:
        raise NotFoundError("会话不存在")
    return [MessageOut.model_validate(m) for m in conv_repo.list_messages(db, conv_id)]


@router.delete("/{conv_id}", status_code=204)
def delete_conv(conv_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    conv = conv_repo.get_conversation(db, conv_id, user.id)
    if conv is None:
        raise NotFoundError("会话不存在")
    conv_repo.delete_conversation(db, conv)
    return Response(status_code=204)
