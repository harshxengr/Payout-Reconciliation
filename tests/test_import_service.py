import pytest
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import sessionmaker

from app.db.connection import database_url
from app.db.models import Merchant, Payout, TransactionEntry, TransactionImport
from app.ingestion.exceptions import CSVValidationError
from app.services import import_service

from sqlalchemy.exc import DataError
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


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


