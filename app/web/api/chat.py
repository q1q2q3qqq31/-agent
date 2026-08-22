"""聊天路由：SSE 流式问答。"""
import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.repositories import conversations as conv_repo
from app.repositories.audit import add_audit
from app.repositories.db import SessionLocal, get_db
from app.services.rag import RagService
from app.web.api.auth import limiter
from app.web.schemas import ChatRequest
from app.web.security import get_current_user

router = APIRouter(prefix="/api", tags=["chat"])
settings = get_settings()
_rag: RagService | None = None


def get_rag() -> RagService:
    global _rag
    if _rag is None:
        _rag = RagService()
    return _rag


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat")
@limiter.limit(settings.rate_limit_chat)
def chat(
    request: Request,
    body: ChatRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
    rag: RagService = Depends(get_rag),
) -> StreamingResponse:
    if body.conversation_id:
        conv = conv_repo.get_conversation(db, body.conversation_id, user.id)
        if conv is None:
            raise NotFoundError("会话不存在")
        history = [{"role": m.role, "content": m.content} for m in conv_repo.list_messages(db, int(conv.id))]
    else:
        conv = conv_repo.create_conversation(db, user.id)
        history = []
        conv.title = body.question[:20]  # type: ignore[assignment]
        db.commit()

    add_audit(
        db,
        user_id=user.id,
        username=user.username,
        action="chat.ask",
        detail=body.question[:200],
        ip=_client_ip(request),
    )

    def gen():
        local = SessionLocal()
        try:
            yield _sse({"type": "conv", "id": int(conv.id), "title": conv.title or "新对话"})
            conv_repo.add_message(local, int(conv.id), "user", body.question, source="")
            streamed: list[str] = []
            final_answer = ""
            final_source = "error"
            for evt in rag.stream_answer(
                body.question,
                history=history[-6:],
                prefer_local_only=body.prefer_local_only,
            ):
                etype = evt["type"]
                if etype == "status":
                    yield _sse({"type": "status", "text": evt["text"]})
                elif etype == "delta":
                    streamed.append(evt["text"])
                    yield _sse({"type": "delta", "text": evt["text"]})
                elif etype == "done":
                    final_source = evt["source"]
                    final_answer = evt.get("answer") or "".join(streamed)
                    yield _sse(
                        {
                            "type": "done",
                            "source": final_source,
                            "answer": final_answer,
                            "sources": evt.get("sources", []),
                        }
                    )
            conv_repo.add_message(local, int(conv.id), "assistant", final_answer, source=final_source)
            conv_repo.touch_conversation(local, int(conv.id))
            add_audit(
                local,
                user_id=user.id,
                username=user.username,
                action="chat.answer",
                detail=f"{final_source}:{final_answer[:120]}",
                ip=_client_ip(request),
            )
        finally:
            local.close()

    return StreamingResponse(gen(), media_type="text/event-stream")
