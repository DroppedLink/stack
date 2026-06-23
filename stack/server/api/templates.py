"""Templates API — CRUD for prompt/library templates."""

from fastapi import APIRouter, Depends, HTTPException, Query

from stack.database import Database
from stack.models import TemplateCreate, TemplateUpdate
from stack.server.dependencies import get_db

router = APIRouter()


@router.get("/templates")
async def list_templates(
    category: str | None = Query(default=None),
    limit: int = 50,
    offset: int = 0,
    db: Database = Depends(get_db),
):
    return await db.get_templates(category, limit=limit, offset=offset)


@router.post("/templates", status_code=201)
async def create_template(body: TemplateCreate, db: Database = Depends(get_db)):
    return await db.create_template(
        name=body.name,
        category=body.category,
        config=body.config,
        description=body.description,
    )


@router.get("/templates/{template_id}")
async def get_template(template_id: str, db: Database = Depends(get_db)):
    t = await db.get_template(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t


@router.patch("/templates/{template_id}")
async def update_template(template_id: str, body: TemplateUpdate, db: Database = Depends(get_db)):
    t = await db.update_template(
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
async def delete_template(template_id: str, db: Database = Depends(get_db)):
    t = await db.get_template(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    await db.delete_template(template_id)
    return {"status": "deleted"}


@router.post("/templates/{template_id}/use")
async def use_template(template_id: str, db: Database = Depends(get_db)):
    t = await db.increment_template_usage(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t


@router.post("/templates/{template_id}/pin")
async def pin_template(template_id: str, db: Database = Depends(get_db)):
    t = await db.toggle_template_pin(template_id)
    if not t:
        raise HTTPException(404, "Template not found")
    return t
