from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import audit
from app.db import get_db
from app.deps import get_current_user
from app.models import ChatConversation, ChatMessage, PolicyCitation, User
from app.schemas import ChatMessageIn, ConversationCreate
from app.services.assistant import answer_question

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

SUGGESTED_QUESTIONS = [
    "What evidence should I collect for suspected plagiarism?",
    "Does this situation potentially constitute academic misconduct?",
    "Which Federation University policy applies to unauthorised AI use?",
    "How should I document and report a concern?",
    "What are the warning signs of contract cheating?",
    "What is the definition of collusion?",
    "What rights does a student have to respond to an allegation?",
    "What is the appropriate reporting pathway for suspected misconduct?",
]


def _message_out(m: ChatMessage) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "meta": m.meta, "created_at": m.created_at.isoformat(),
            "citations": [{"key": c.citation_key, "chunk_id": c.chunk_id, "policy_title": c.chunk.document.title,
                           "policy_code": c.chunk.document.policy_code, "document_id": c.chunk.document_id,
                           "version_label": c.chunk.document.version_label, "section": c.chunk.section_title,
                           "clause": c.chunk.clause_ref, "page": c.chunk.page_number,
                           "source_url": c.chunk.document.source_url, "excerpt": c.chunk.text,
                           "is_current": c.chunk.document.is_current} for c in m.citations]}


def _own(conversation_id: int, user: User, db: Session) -> ChatConversation:
    conv = db.get(ChatConversation, conversation_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found.")
    return conv


@router.get("/suggestions")
def suggestions(user: User = Depends(get_current_user)):
    return SUGGESTED_QUESTIONS


@router.get("/conversations")
def list_conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChatConversation).where(ChatConversation.user_id == user.id)
                      .order_by(ChatConversation.updated_at.desc()).limit(50)).all()
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationCreate, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    conv = ChatConversation(user_id=user.id, title=(body.title or "New conversation")[:200])
    db.add(conv)
    db.commit()
    return {"id": conv.id, "title": conv.title, "updated_at": conv.updated_at.isoformat(), "messages": []}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _own(conversation_id, user, db)
    return {"id": conv.id, "title": conv.title, "updated_at": conv.updated_at.isoformat(),
            "messages": [_message_out(m) for m in conv.messages]}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_own(conversation_id, user, db))
    db.commit()


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def send_message(conversation_id: int, body: ChatMessageIn, request: Request, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    conv = _own(conversation_id, user, db)
    history = [{"role": m.role, "content": m.content} for m in conv.messages]
    question = body.content.strip()
    db.add(ChatMessage(conversation_id=conv.id, role="user", content=question))
    if not conv.messages and conv.title == "New conversation":
        conv.title = question[:80]
    answer = answer_question(db, question, history)
    reply = ChatMessage(conversation_id=conv.id, role="assistant", content=answer.content,
                        meta={"clarifying_questions": answer.clarifying_questions, "provider": answer.provider,
                              "grounded": answer.grounded})
    db.add(reply)
    db.flush()
    for c in answer.citations:
        db.add(PolicyCitation(chunk_id=c["chunk_id"], chat_message_id=reply.id, citation_key=c["key"],
                              relevance=c["relevance"], context="assistant"))
    audit(db, "assistant.question", user, entity_type="conversation", entity_id=conv.id, request=request,
          details={"citations": len(answer.citations), "provider": answer.provider})
    db.commit()
    db.refresh(reply)
    return {"conversation": {"id": conv.id, "title": conv.title}, "message": _message_out(reply)}
