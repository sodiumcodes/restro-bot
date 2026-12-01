"""Public cafe listing endpoint for frontend cafe selection."""
from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.router import cafe_router as router
from app.database.connection import get_db
from app.database.models import Cafe


class CafeListItem(BaseModel):
    """Public cafe metadata returned to the customer UI."""

    id: str
    name: str
    tagline: str | None = None
    cuisine: str | None = None


@router.get("", response_model=list[CafeListItem])
def list_cafes(db: Session = Depends(get_db)) -> list[CafeListItem]:
    """Return all configured cafes ordered by cafe_id."""
    cafes = db.scalars(select(Cafe).order_by(Cafe.cafe_id)).all()
    return [
        CafeListItem(
            id=c.cafe_id,
            name=c.name,
            tagline=c.tagline,
            cuisine=c.cuisine,
        )
        for c in cafes
    ]
