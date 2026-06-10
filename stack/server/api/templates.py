"""Templates API — CRUD for prompt/library templates."""

from fastapi import APIRouter, HTTPException, Query

from stack.database import Database
from stack.models import TemplateCreate, TemplateUpdate

router = APIRouter()

_db: Database | None = None


def init_templates(db: Database):
    global _db
    _db = db


@router.get("/templates")
async def list_templates(category: str | None = Query(default=None), limit: int = 50, offset: int = 0):
    return await _db.get_templates(category, limit=limit, offset=offset)


@router.post("/templates", status_code=201)
async def create_template(body: TemplateCreate):
    return await _db.create_template(
        name=body.name,
        category=body.category,
        config=body.config,
        description=body.description,
    )


@router.get("/templates/{template_id}")
async def get_template(template_id: str):
    t = await _db.get_template(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t


@router.patch("/templates/{template_id}")
async def update_template(template_id: str, body: TemplateUpdate):
    t = await _db.update_template(
        template_id,
        name=body.name,
        category=body.category,
        description=body.description,
        config=body.config,
    )
    if not t:
        raise HTTPException(404, "Template not found")
    return t


@router.delete("/templates/{template_id}")
async def delete_template(template_id: str):
    t = await _db.get_template(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    await _db.delete_template(template_id)
    return {"status": "deleted"}


@router.post("/templates/{template_id}/use")
async def use_template(template_id: str):
    t = await _db.increment_template_usage(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t


@router.post("/templates/{template_id}/pin")
async def pin_template(template_id: str):
    t = await _db.toggle_template_pin(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t
