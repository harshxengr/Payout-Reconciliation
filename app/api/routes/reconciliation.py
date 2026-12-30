from fastapi import APIRouter, Depends, HTTPException, status
from typing import Annotated

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.reconciliation_service import (
    get_reconciliation_report,
    reconcile_imported_payout,
)

router = APIRouter(tags=["reconciliation"])


class ReconciliationRequest(BaseModel):
    actual_payout_cents: Annotated[
        int,
        Field(
            strict=True,
            ge=-(2**63),
            le=(2**63) - 1,
        ),
    ]


class TransactionResponse(BaseModel):
    entry_id: str
    gross_cents: int
    fee_cents: int


class TransactionIssueResponse(BaseModel):
    entry_id: str
    reason: str
    book_transaction: TransactionResponse | None
    provider_transaction: TransactionResponse | None


class ReconciliationReportResponse(BaseModel):
    books_net_cents: int
    provider_net_cents: int
    actual_payout_cents: int
    payout_difference_cents: int
    status: str
    transaction_issues: list[TransactionIssueResponse]


class ReconciliationResponse(BaseModel):
    report_id: int
    payout_id: int
    books_import_id: int
    provider_import_id: int
    report: ReconciliationReportResponse


def serialize_report(report):
    return {
        "books_net_cents": report.books_net_cents,
        "provider_net_cents": report.provider_net_cents,
        "actual_payout_cents": report.actual_payout_cents,
        "payout_difference_cents": report.payout_difference_cents,
        "status": report.status,
        "transaction_issues": [
            {
                "entry_id": issue.entry_id,
                "reason": issue.reason,
                "book_transaction": (
                    {
                        "entry_id": issue.book_transaction.entry_id,
                        "gross_cents": issue.book_transaction.gross_cents,
                        "fee_cents": issue.book_transaction.fee_cents,
                    }
                    if issue.book_transaction
                    else None
                ),
                "provider_transaction": (
                    {
                        "entry_id": issue.provider_transaction.entry_id,
                        "gross_cents": issue.provider_transaction.gross_cents,
                        "fee_cents": issue.provider_transaction.fee_cents,
                    }
                    if issue.provider_transaction
                    else None
                ),
            }
            for issue in report.transaction_issues
        ],
    }


@router.post(
    "/payouts/{payout_id}/reconciliation",
    response_model=ReconciliationResponse,
)
def create_reconciliation(
    payout_id: int,
    request: ReconciliationRequest,
    db: Session = Depends(get_db),
):
    try:
        report = reconcile_imported_payout(
            db,
            payout_id=payout_id,
            actual_payout_cents=request.actual_payout_cents,
        )

        db.commit()

    except LookupError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return {
        "report_id": report.report_id,
        "payout_id": report.payout_id,
        "books_import_id": report.books_import_id,
        "provider_import_id": report.provider_import_id,
        "report": serialize_report(report.report),
    }


@router.get(
    "/reconciliation-reports/{report_id}",
    response_model=ReconciliationResponse,
)
def read_reconciliation_report(
    report_id: int,
    db: Session = Depends(get_db),
):
    try:
        saved = get_reconciliation_report(
            db,
            report_id=report_id,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return {
        "report_id": saved.report_id,
        "payout_id": saved.payout_id,
        "books_import_id": saved.books_import_id,
        "provider_import_id": saved.provider_import_id,
        "report": serialize_report(saved.report),
    }
