import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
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
from app.db.session import get_db
from app.main import app
from app.services import import_service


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


@pytest.fixture
def client(test_session_factory):

    def override_get_db():

        db = test_session_factory()

        try:
            yield db

        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client

    finally:
        app.dependency_overrides.pop(get_db, None)