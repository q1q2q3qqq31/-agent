"""会话仓储。"""
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.repositories.db import Conversation, Message


def create_conversation(db: Session, user_id: int, title: str = "新对话") -> Conversation:
    conv = Conversation(user_id=user_id, title=title)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, user_id: int) -> list[Conversation]:
    return list(
        db.scalars(
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(Conversation.updated_at.desc())
        )
    )


def get_conversation(db: Session, conv_id: int, user_id: int) -> Conversation | None:
    return db.scalar(
        select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
    )


def delete_conversation(db: Session, conv: Conversation) -> None:
    db.execute(delete(Message).where(Message.conversation_id == conv.id))
    db.delete(conv)
    db.commit()


def add_message(db: Session, conversation_id: int, role: str, content: str, source: str = "") -> Message:
    msg = Message(conversation_id=conversation_id, role=role, content=content, source=source)
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def list_messages(db: Session, conversation_id: int) -> list[Message]:
    return list(
        db.scalars(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id)
        )
    )


def touch_conversation(db: Session, conv_id: int) -> None:
    conv = db.get(Conversation, conv_id)
    if conv is not None:
        db.add(conv)
        db.commit()
