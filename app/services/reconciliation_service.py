from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ReconciliationIssueRecord,
    ReconciliationReportRecord,
    TransactionEntry,
    TransactionImport,
)
from app.domain.models import ReconciliationIssue, ReconciliationReport, Transaction
from app.domain.reconciliation import reconcile_payout


@dataclass(frozen=True)
class StoredReconciliationReport:
    report_id: int
    payout_id: int
    books_import_id: int
    provider_import_id: int
    report: ReconciliationReport


def _get_latest_completed_import(
    session: Session,
    *,
    payout_id: int,
    source: str,
) -> TransactionImport:

    if source not in {"books", "provider"}:
        raise ValueError("Invalid import source")

    import_record = session.scalar(
        select(TransactionImport)
        .where(
            TransactionImport.payout_id == payout_id,
            TransactionImport.source == source,
            TransactionImport.status == "completed",
        )
        .order_by(TransactionImport.version.desc())
        .limit(1)
    )

    if import_record is None:
        raise LookupError(f"No completed {source} import found for payout {payout_id}")

    return import_record


def _get_import_entries(
    session: Session,
    import_id: int,
) -> list[TransactionEntry]:

    return list(
        session.scalars(
            select(TransactionEntry)
            .where(TransactionEntry.import_id == import_id)
            .order_by(TransactionEntry.id)
        ).all()
    )


def _convert_to_transactions(
    entries: list[TransactionEntry],
) -> list[Transaction]:

    return [
        Transaction(
            entry_id=entry.entry_id,
            gross_cents=entry.gross_cents,
            fee_cents=entry.fee_cents,
        )
        for entry in entries
    ]


def get_latest_imported_transactions(
    session: Session,
    *,
    payout_id: int,
    source: str,
) -> list[Transaction]:

    import_record = _get_latest_completed_import(
        session,
        payout_id=payout_id,
        source=source,
    )

    entries = _get_import_entries(session, import_record.id)

    return _convert_to_transactions(entries)


def reconcile_imported_payout(
    session: Session,
    *,
    payout_id: int,
    actual_payout_cents: int,
) -> StoredReconciliationReport:

    # 1. Find the latest completed imports
    books_import = _get_latest_completed_import(
        session,
        payout_id=payout_id,
        source="books",
    )

    provider_import = _get_latest_completed_import(
        session,
        payout_id=payout_id,
        source="provider",
    )

    # 2. Retrieve their database entries
    books_entries = _get_import_entries(session, books_import.id)
    provider_entries = _get_import_entries(session, provider_import.id)

    # 3. Convert entries into domain transactions
    books = _convert_to_transactions(books_entries)
    providers = _convert_to_transactions(provider_entries)

    # 4. Run the existing reconciliation engine
    report = reconcile_payout(
        books,
        providers,
        actual_payout_cents=actual_payout_cents,
    )

    # 5. Create the report database record
    report_record = ReconciliationReportRecord(
        payout_id=payout_id,
        books_import_id=books_import.id,
        provider_import_id=provider_import.id,
        books_net_cents=report.books_net_cents,
        provider_net_cents=report.provider_net_cents,
        actual_payout_cents=report.actual_payout_cents,
        payout_difference_cents=report.payout_difference_cents,
        status=report.status,
    )

    session.add(report_record)
    session.flush()

    # 6. Create lookup maps for database transaction IDs
    books_by_entry_id = {entry.entry_id: entry for entry in books_entries}

    providers_by_entry_id = {entry.entry_id: entry for entry in provider_entries}

    # 7. Save each reconciliation issue
    issue_records = []

    for issue in report.transaction_issues:
        book_entry = books_by_entry_id.get(issue.entry_id)
        provider_entry = providers_by_entry_id.get(issue.entry_id)

        issue_records.append(
            ReconciliationIssueRecord(
                report_id=report_record.id,
                entry_id=issue.entry_id,
                reason=issue.reason,
                book_entry_id=book_entry.id if book_entry else None,
                provider_entry_id=(provider_entry.id if provider_entry else None),
            )
        )

    session.add_all(issue_records)
    session.flush()

    # 8. Return the saved report with its database identifiers

    return StoredReconciliationReport(
        report_id=report_record.id,
        payout_id=report_record.payout_id,
        books_import_id=report_record.books_import_id,
        provider_import_id=report_record.provider_import_id,
        report=report,
    )


def get_reconciliation_report(
    session: Session,
    *,
    report_id: int,
) -> StoredReconciliationReport:

    # 1. Retrieve the saved report
    report_record = session.get(
        ReconciliationReportRecord,
        report_id,
    )

    if report_record is None:
        raise LookupError(f"Reconciliation report {report_id} not found")

    # 2. Retrieve all issues associated with this report
    issue_records = session.scalars(
        select(ReconciliationIssueRecord)
        .where(ReconciliationIssueRecord.report_id == report_id)
        .order_by(ReconciliationIssueRecord.id)
    ).all()

    # 3. Collect referenced transaction database IDs
    entry_ids = {
        entry_id
        for issue in issue_records
        for entry_id in (
            issue.book_entry_id,
            issue.provider_entry_id,
        )
        if entry_id is not None
    }

    # 4. Retrieve all referenced transaction records
    entries = []

    if entry_ids:
        entries = session.scalars(
            select(TransactionEntry).where(TransactionEntry.id.in_(entry_ids))
        ).all()

    entries_by_id = {entry.id: entry for entry in entries}

    # 5. Convert database entries into domain transactions
    def convert_entry(entry_id):
        entry = entries_by_id.get(entry_id)

        if entry is None:
            return None

        return Transaction(
            entry_id=entry.entry_id,
            gross_cents=entry.gross_cents,
            fee_cents=entry.fee_cents,
        )

    # 6. Reconstruct the reconciliation issues
    issues = [
        ReconciliationIssue(
            entry_id=issue.entry_id,
            reason=issue.reason,
            book_transaction=convert_entry(issue.book_entry_id),
            provider_transaction=convert_entry(issue.provider_entry_id),
        )
        for issue in issue_records
    ]

    # 7. Reconstruct the original report
    report = ReconciliationReport(
        books_net_cents=report_record.books_net_cents,
        provider_net_cents=report_record.provider_net_cents,
        actual_payout_cents=report_record.actual_payout_cents,
        payout_difference_cents=report_record.payout_difference_cents,
        transaction_issues=issues,
        status=report_record.status,
    )

    return StoredReconciliationReport(
        report_id=report_record.id,
        payout_id=report_record.payout_id,
        books_import_id=report_record.books_import_id,
        provider_import_id=report_record.provider_import_id,
        report=report,
    )
