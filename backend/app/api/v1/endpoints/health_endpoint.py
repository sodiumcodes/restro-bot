from fastapi import Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.v1.router import health_router as router
from app.database.connection import get_db


@router.get("")
async def health_check(db: Session = Depends(get_db)):
    """Verify API and database connectivity."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "db": "ok"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "db": "unavailable"},
        )
