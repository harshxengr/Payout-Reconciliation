from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import sessionmaker

from app.db.connection import database_url
from app.db.models import (
    Merchant,
    Payout,
    ReconciliationIssueRecord,
    ReconciliationReportRecord,
    TransactionEntry,
    TransactionImport,
)
from app.domain.models import Transaction
from app.ingestion.exceptions import CSVValidationError
from app.services import import_service
from app.services.reconciliation_service import (
    get_latest_imported_transactions,
    get_reconciliation_report,
    reconcile_imported_payout,
)


@pytest.fixture(scope="session")
def test_session_factory():

    test_url = database_url.set(database="reconciliation_test_db")

    test_engine = create_engine(test_url)

    try:
        with test_engine.connect() as connection:
            database_name = connection.scalar(text("SELECT current_database()"))

            assert database_name == "reconciliation_test_db"

        yield sessionmaker(bind=test_engine)

    finally:
        test_engine.dispose()


@pytest.fixture
def test_payout(test_session_factory, monkeypatch):

    monkeypatch.setattr(import_service, "SessionLocal", test_session_factory)

    with test_session_factory.begin() as session:
        merchant = Merchant(name="Test Store")
        session.add(merchant)
        session.flush()

        payout = Payout(
            merchant_id=merchant.id,
            provider="stripe",
            provider_payout_id="test_po_001",
            currency="USD",
        )

        session.add(payout)
        session.flush()

        merchant_id = merchant.id
        payout_id = payout.id

    try:
        yield payout_id

    finally:
        with test_session_factory.begin() as session:
            session.execute(
                delete(ReconciliationIssueRecord).where(
                    ReconciliationIssueRecord.report_id.in_(
                        select(ReconciliationReportRecord.id).where(
                            ReconciliationReportRecord.payout_id == payout_id
                        )
                    )
                )
            )

            session.execute(
                delete(ReconciliationReportRecord).where(
                    ReconciliationReportRecord.payout_id == payout_id
                )
            )

            session.execute(
                delete(TransactionEntry).where(
                    TransactionEntry.import_id.in_(
                        select(TransactionImport.id).where(
                            TransactionImport.payout_id == payout_id
                        )
                    )
                )
            )

            session.execute(
                delete(TransactionImport).where(
                    TransactionImport.payout_id == payout_id
                )
            )

            session.execute(delete(Payout).where(Payout.id == payout_id))

            session.execute(delete(Merchant).where(Merchant.id == merchant_id))


def create_csv(tmp_path, rows):

    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\n" + rows, encoding="utf-8")

    return file_path


def test_successful_import(tmp_path, test_payout, test_session_factory):

    file_path = create_csv(tmp_path, "ch_1,10000,300\n")

    result = import_service.import_transactions(test_payout, "books", file_path)

    assert result.version == 1
    assert result.row_count == 1
    assert result.reused is False

    with test_session_factory() as session:
        entry = session.scalar(
            select(TransactionEntry).where(
                TransactionEntry.import_id == result.import_id
            )
        )

        assert entry.entry_id == "ch_1"
        assert entry.gross_cents == 10000
        assert entry.fee_cents == 300


def test_duplicate_import(tmp_path, test_payout):

    file_path = create_csv(tmp_path, "ch_1,10000,300\n")

    first = import_service.import_transactions(test_payout, "books", file_path)

    second = import_service.import_transactions(test_payout, "books", file_path)

    assert first.import_id == second.import_id
    assert first.version == second.version
    assert second.reused is True


def test_new_import_version(tmp_path, test_payout):

    file_path = create_csv(tmp_path, "ch_1,10000,300\n")

    first = import_service.import_transactions(test_payout, "books", file_path)

    file_path = create_csv(tmp_path, "ch_1,11000,300\n")

    second = import_service.import_transactions(test_payout, "books", file_path)

    assert first.import_id != second.import_id
    assert first.version == 1
    assert second.version == 2
    assert second.reused is False


def test_invalid_csv_import(tmp_path, test_payout, test_session_factory):

    file_path = create_csv(tmp_path, "ch_1,abc,300\n")

    with pytest.raises(CSVValidationError):
        import_service.import_transactions(test_payout, "books", file_path)

    with test_session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(TransactionImport)
            .where(TransactionImport.payout_id == test_payout)
        )

        assert count == 0


def test_import_rollback(tmp_path, test_payout, test_session_factory):

    file_path = create_csv(tmp_path, "ch_1,10000,300\nch_2,9223372036854775808,180\n")

    with pytest.raises(DataError):
        import_service.import_transactions(test_payout, "books", file_path)

    with test_session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(TransactionImport)
            .where(TransactionImport.payout_id == test_payout)
        )

        assert count == 0


def test_concurrent_duplicate_import(tmp_path, test_payout, test_session_factory):

    file_path = create_csv(tmp_path, "ch_1,10000,300\n")

    barrier = Barrier(2)

    def run_import():

        barrier.wait(timeout=10)

        return import_service.import_transactions(test_payout, "books", file_path)

    with ThreadPoolExecutor(max_workers=2) as executor:
        future1 = executor.submit(run_import)
        future2 = executor.submit(run_import)

        result1 = future1.result()
        result2 = future2.result()

    assert result1.import_id == result2.import_id

    assert sorted([result1.reused, result2.reused]) == [False, True]

    with test_session_factory() as session:
        count = session.scalar(
            select(func.count())
            .select_from(TransactionImport)
            .where(TransactionImport.payout_id == test_payout)
        )

        assert count == 1


def test_get_latest_imported_transactions(tmp_path, test_payout, test_session_factory):
    # First import: version 1
    file_path = create_csv(tmp_path, "ch_1,10000,300\n")
    import_service.import_transactions(test_payout, "books", file_path)

    # Second import: version 2
    file_path = create_csv(tmp_path, "ch_1,11000,300\n")
    import_service.import_transactions(test_payout, "books", file_path)

    # Retrieve transactions from the latest import
    with test_session_factory() as session:
        transactions = get_latest_imported_transactions(
            session,
            payout_id=test_payout,
            source="books",
        )

    assert transactions == [
        Transaction(
            entry_id="ch_1",
            gross_cents=11000,
            fee_cents=300,
        )
    ]


def test_get_latest_imported_transactions_not_found(test_payout, test_session_factory):
    with test_session_factory() as session:  # noqa: SIM117
        with pytest.raises(LookupError, match="No completed books import"):
            get_latest_imported_transactions(
                session,
                payout_id=test_payout,
                source="books",
            )


def test_get_latest_imported_transactions_invalid_source(
    test_payout, test_session_factory
):
    with test_session_factory() as session:  # noqa: SIM117
        with pytest.raises(ValueError, match="Invalid import source"):
            get_latest_imported_transactions(
                session,
                payout_id=test_payout,
                source="invalid",
            )


def test_reconcile_imported_payout_success(tmp_path, test_payout, test_session_factory):
    books_file = tmp_path / "books.csv"
    provider_file = tmp_path / "provider.csv"

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\nch_2,6000,180\n"

    books_file.write_text(csv_content)
    provider_file.write_text(csv_content)

    import_service.import_transactions(test_payout, "books", books_file)

    import_service.import_transactions(test_payout, "provider", provider_file)

    with test_session_factory() as session:
        report = reconcile_imported_payout(
            session,
            payout_id=test_payout,
            actual_payout_cents=15520,
        )

    assert report.books_net_cents == 15520
    assert report.provider_net_cents == 15520
    assert report.payout_difference_cents == 0
    assert report.transaction_issues == []
    assert report.status == "reconciled"


def test_reconcile_imported_payout_detects_fee_mismatch(
    tmp_path, test_payout, test_session_factory
):
    books_file = tmp_path / "books.csv"
    provider_file = tmp_path / "provider.csv"

    books_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,300\n")

    provider_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,350\n")

    import_service.import_transactions(test_payout, "books", books_file)

    import_service.import_transactions(test_payout, "provider", provider_file)

    with test_session_factory() as session:
        report = reconcile_imported_payout(
            session,
            payout_id=test_payout,
            actual_payout_cents=9650,
        )

    assert report.payout_difference_cents == 0
    assert len(report.transaction_issues) == 1
    assert report.transaction_issues[0].reason == "fee_mismatch"
    assert report.status == "unreconciled"


def test_reconcile_imported_payout_missing_provider_import(
    tmp_path, test_payout, test_session_factory
):
    books_file = tmp_path / "books.csv"

    books_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,300\n")

    import_service.import_transactions(test_payout, "books", books_file)

    with test_session_factory() as session:  # noqa: SIM117
        with pytest.raises(LookupError, match="No completed provider import"):
            reconcile_imported_payout(
                session,
                payout_id=test_payout,
                actual_payout_cents=9700,
            )


def test_reconciliation_report_is_persisted(
    tmp_path, test_payout, test_session_factory
):
    books_file = create_csv(tmp_path, "ch_1,10000,300\n")

    provider_file = tmp_path / "provider.csv"
    provider_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,300\n")

    import_service.import_transactions(test_payout, "books", books_file)

    import_service.import_transactions(test_payout, "provider", provider_file)

    with test_session_factory.begin() as session:
        report = reconcile_imported_payout(
            session,
            payout_id=test_payout,
            actual_payout_cents=9700,
        )

        assert report.status == "reconciled"

    with test_session_factory() as session:
        saved_report = session.scalar(
            select(ReconciliationReportRecord).where(
                ReconciliationReportRecord.payout_id == test_payout
            )
        )

        assert saved_report is not None
        assert saved_report.books_net_cents == 9700
        assert saved_report.provider_net_cents == 9700
        assert saved_report.status == "reconciled"


def test_reconciliation_issues_are_persisted(
    tmp_path, test_payout, test_session_factory
):
    books_file = create_csv(tmp_path, "ch_1,10000,300\n")

    provider_file = tmp_path / "provider.csv"
    provider_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,350\n")

    import_service.import_transactions(test_payout, "books", books_file)

    import_service.import_transactions(test_payout, "provider", provider_file)

    with test_session_factory.begin() as session:
        report = reconcile_imported_payout(
            session,
            payout_id=test_payout,
            actual_payout_cents=9650,
        )

        assert report.status == "unreconciled"

    with test_session_factory() as session:
        saved_report = session.scalar(
            select(ReconciliationReportRecord).where(
                ReconciliationReportRecord.payout_id == test_payout
            )
        )

        saved_issues = session.scalars(
            select(ReconciliationIssueRecord).where(
                ReconciliationIssueRecord.report_id == saved_report.id
            )
        ).all()

        assert len(saved_issues) == 1

        issue = saved_issues[0]

        assert issue.entry_id == "ch_1"
        assert issue.reason == "fee_mismatch"
        assert issue.book_entry_id is not None
        assert issue.provider_entry_id is not None


def test_get_saved_reconciliation_report(tmp_path, test_payout, test_session_factory):
    books_file = create_csv(tmp_path, "ch_1,10000,300\n")

    provider_file = tmp_path / "provider.csv"
    provider_file.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,350\n")

    import_service.import_transactions(test_payout, "books", books_file)

    import_service.import_transactions(test_payout, "provider", provider_file)

    # Create and commit the report
    with test_session_factory.begin() as session:
        reconcile_imported_payout(
            session,
            payout_id=test_payout,
            actual_payout_cents=9650,
        )

    # Find the saved report
    with test_session_factory() as session:
        report_id = session.scalar(
            select(ReconciliationReportRecord.id).where(
                ReconciliationReportRecord.payout_id == test_payout
            )
        )

        saved = get_reconciliation_report(
            session,
            report_id=report_id,
        )

    assert saved.payout_id == test_payout
    assert saved.report.status == "unreconciled"
    assert saved.report.books_net_cents == 9700
    assert saved.report.provider_net_cents == 9650

    assert len(saved.report.transaction_issues) == 1

    issue = saved.report.transaction_issues[0]

    assert issue.entry_id == "ch_1"
    assert issue.reason == "fee_mismatch"
    assert issue.book_transaction.fee_cents == 300
    assert issue.provider_transaction.fee_cents == 350


def test_get_nonexistent_reconciliation_report(
    test_session_factory,
):
    with test_session_factory() as session:  # noqa: SIM117
        with pytest.raises(
            LookupError,
            match="Reconciliation report 999999 not found",
        ):
            get_reconciliation_report(
                session,
                report_id=999999,
            )
