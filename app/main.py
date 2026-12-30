from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes.imports import router as imports_router
from app.api.routes.reconciliation import router as reconciliation_router
from app.db.session import get_db

app = FastAPI(
    title="Payout Reconciliation API",
    description="API for importing transactions and reconciling payouts.",
    version="0.1.0",
)

app.include_router(imports_router)
app.include_router(reconciliation_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/health/db")
def database_health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable",
        ) from exc

    return {"database": "ok"}