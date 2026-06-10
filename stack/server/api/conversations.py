from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from stack.database import Database

router = APIRouter()

_db: Database | None = None


def init_conversations(db: Database):
    global _db
    _db = db


class CreateConversationBody(BaseModel):
    id: str
    title: str
    category: str = "chat"


class SaveMessageBody(BaseModel):
    role: str
    content: str = ""
    reasoning: str | None = None
    audio_url: str | None = None


@router.get("/conversations")
async def list_conversations(category: str | None = Query(default=None), limit: int = 50, offset: int = 0):
    return await _db.list_conversations(category, limit=limit, offset=offset)


@router.post("/conversations", status_code=201)
async def create_conversation(body: CreateConversationBody):
    try:
        return await _db.create_conversation(body.id, body.title, body.category)
    except Exception as e:
        if "UNIQUE constraint" in str(e):
            raise HTTPException(409, "Conversation already exists")
        raise


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    conv = await _db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return conv


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str):
    conv = await _db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    await _db.delete_conversation(conversation_id)
    return {"status": "deleted"}


@router.post("/conversations/{conversation_id}/messages", status_code=201)
async def save_message(conversation_id: str, body: SaveMessageBody):
    conv = await _db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(404, "Conversation not found")
    return await _db.save_message(
        conversation_id, body.role, body.content, body.reasoning, body.audio_url,
    )
