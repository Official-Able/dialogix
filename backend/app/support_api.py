from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.core.database import get_db
from app.core.email import send_support_ticket_notice
from app.core.security import require_platform_admin

public_router = APIRouter(prefix="/api/v1/support", tags=["support"])
admin_router = APIRouter(prefix="/api/v1/admin/support", tags=["support administration"])


def ticket_dict(item: models.SupportTicket) -> dict:
    return {key: getattr(item, key) for key in ("id", "name", "email", "category", "subject", "message", "page_url", "status", "created_at", "resolved_at")}


@public_router.post("/tickets", status_code=201)
async def create_ticket(data: schemas.SupportTicketCreate, db: Session = Depends(get_db)):
    if data.website:
        raise HTTPException(422, "Unable to submit support request")
    recent = db.scalar(select(models.SupportTicket).where(models.SupportTicket.email == data.email.lower(), models.SupportTicket.created_at >= datetime.now(timezone.utc).replace(second=0, microsecond=0)).limit(1))
    if recent:
        raise HTTPException(429, "Please wait a moment before submitting another request")
    item = models.SupportTicket(name=data.name.strip(), email=data.email.strip().lower(), category=data.category, subject=data.subject.strip(), message=data.message.strip(), page_url=data.page_url)
    db.add(item); db.flush()
    await send_support_ticket_notice(db, item)
    db.commit(); db.refresh(item)
    return {"id": item.id, "status": item.status, "message": "Your request was received by Dialogix support."}


@admin_router.get("/tickets")
def tickets(_: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return [ticket_dict(item) for item in db.scalars(select(models.SupportTicket).order_by(models.SupportTicket.created_at.desc()).limit(250))]


@admin_router.post("/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: str, _: models.User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    item = db.get(models.SupportTicket, ticket_id)
    if not item: raise HTTPException(404, "Support ticket not found")
    item.status = "resolved"; item.resolved_at = datetime.now(timezone.utc); db.commit(); db.refresh(item)
    return ticket_dict(item)
