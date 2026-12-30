from sqlalchemy import select

from app.api.routes import imports as import_routes
from app.db.models import Payout, TransactionEntry, TransactionImport


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health_endpoint(client):
    response = client.get("/health/db")

    assert response.status_code == 200
    assert response.json() == {"database": "ok"}


def test_successful_csv_upload(client, test_payout, test_session_factory):

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\nch_2,6000,180\n"

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    assert response.status_code == 200

    result = response.json()

    assert result["version"] == 1
    assert result["row_count"] == 2
    assert result["reused"] is False

    # Verify the import was saved in PostgreSQL
    with test_session_factory() as session:
        import_record = session.get(
            TransactionImport,
            result["import_id"],
        )

        assert import_record is not None
        assert import_record.payout_id == test_payout
        assert import_record.source == "books"
        assert import_record.version == 1
        assert import_record.status == "completed"
        assert import_record.row_count == 2

        # Verify transaction entries were saved
        entries = session.scalars(
            select(TransactionEntry)
            .where(TransactionEntry.import_id == import_record.id)
            .order_by(TransactionEntry.entry_id)
        ).all()

        assert len(entries) == 2

        assert [
            (entry.entry_id, entry.gross_cents, entry.fee_cents) for entry in entries
        ] == [
            ("ch_1", 10000, 300),
            ("ch_2", 6000, 180),
        ]


def test_duplicate_csv_upload(
    client,
    test_payout,
    test_session_factory,
):

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\nch_2,6000,180\n"

    # First upload
    first_response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    # Second upload: exactly the same file
    second_response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_result = first_response.json()
    second_result = second_response.json()

    # Both uploads must refer to the same import.
    assert first_result["import_id"] == second_result["import_id"]

    assert first_result["version"] == 1
    assert second_result["version"] == 1

    assert first_result["reused"] is False
    assert second_result["reused"] is True

    # Verify that only one import exists in PostgreSQL.
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport).where(
                TransactionImport.payout_id == test_payout,
                TransactionImport.source == "books",
            )
        ).all()

        assert len(imports) == 1

        entries = session.scalars(
            select(TransactionEntry).where(
                TransactionEntry.import_id == first_result["import_id"]
            )
        ).all()

        assert len(entries) == 2


def test_new_import_version(
    client,
    test_payout,
    test_session_factory,
):

    first_csv = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    second_csv = "entry_id,gross_cents,fee_cents\nch_1,11000,300\n"

    # First upload: create version 1
    first_response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books-v1.csv",
                first_csv.encode("utf-8"),
                "text/csv",
            )
        },
    )

    # Second upload: changed file, create version 2
    second_response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books-v2.csv",
                second_csv.encode("utf-8"),
                "text/csv",
            )
        },
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_result = first_response.json()
    second_result = second_response.json()

    # Verify API responses
    assert first_result["version"] == 1
    assert second_result["version"] == 2

    assert first_result["reused"] is False
    assert second_result["reused"] is False

    assert first_result["import_id"] != second_result["import_id"]

    # Verify both versions exist in PostgreSQL
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport)
            .where(
                TransactionImport.payout_id == test_payout,
                TransactionImport.source == "books",
            )
            .order_by(TransactionImport.version)
        ).all()

        assert len(imports) == 2

        assert [record.version for record in imports] == [1, 2]

        # Verify the original version was preserved
        first_entry = session.scalar(
            select(TransactionEntry).where(
                TransactionEntry.import_id == first_result["import_id"]
            )
        )

        assert first_entry.gross_cents == 10000

        # Verify the updated transaction was saved in version 2
        second_entry = session.scalar(
            select(TransactionEntry).where(
                TransactionEntry.import_id == second_result["import_id"]
            )
        )

        assert second_entry.gross_cents == 11000


def test_invalid_csv_upload(
    client,
    test_payout,
    test_session_factory,
):

    csv_content = "entry_id,gross_cents,fee_cents\nch_invalid,1000,-50\n"

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "invalid.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    # Verify HTTP validation response
    assert response.status_code == 422

    assert response.json() == {
        "detail": {
            "row_number": 2,
            "message": "Fee cannot be negative",
        }
    }

    # Verify that nothing was saved in PostgreSQL
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport).where(
                TransactionImport.payout_id == test_payout,
                TransactionImport.source == "books",
            )
        ).all()

        assert imports == []

        entries = session.scalars(
            select(TransactionEntry).where(TransactionEntry.entry_id == "ch_invalid")
        ).all()

        assert entries == []


def test_nonexistent_payout_returns_404(
    client,
    test_payout,
    test_session_factory,
):

    missing_payout_id = test_payout + 1_000_000

    # Confirm that this payout does not exist.
    with test_session_factory() as session:
        assert session.get(Payout, missing_payout_id) is None

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    response = client.post(
        f"/payouts/{missing_payout_id}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    # Verify HTTP error response.
    assert response.status_code == 404
    assert response.json() == {"detail": "Payout not found"}

    # Verify no import was created.
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport).where(
                TransactionImport.payout_id == missing_payout_id
            )
        ).all()

        assert imports == []


def test_invalid_import_source_returns_422(
    client,
    test_payout,
    test_session_factory,
):

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "unknown"},
        files={
            "file": (
                "books.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    assert response.status_code == 422

    # Verify that no import was created.
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport).where(TransactionImport.payout_id == test_payout)
        ).all()

        assert imports == []


def test_oversized_csv_upload_returns_413(
    client,
    test_payout,
    test_session_factory,
    monkeypatch,
):

    # Use a small limit so the test doesn't need a 10 MiB file.
    monkeypatch.setattr(import_routes, "MAX_UPLOAD_BYTES", 16)

    csv_content = b"x" * 17

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "large.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 413

    assert response.json() == {
        "detail": "Uploaded file exceeds the maximum allowed size of 10 MiB"
    }

    # Verify that nothing was imported.
    with test_session_factory() as session:
        imports = session.scalars(
            select(TransactionImport).where(TransactionImport.payout_id == test_payout)
        ).all()

        assert imports == []


def test_filename_too_long_returns_422(
    client,
    test_payout,
    test_session_factory,
    monkeypatch,
):

    # Reduce the limit for testing.
    monkeypatch.setattr(
        import_routes,
        "MAX_FILENAME_LENGTH",
        12,
    )

    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "this-filename-is-too-long.csv",
                csv_content.encode("utf-8"),
                "text/csv",
            )
        },
    )

    assert response.status_code == 422

    assert response.json() == {"detail": "Filename must be 12 characters or fewer"}

    # Verify that nothing was imported.
    with test_session_factory() as session:
        records = session.scalars(
            select(TransactionImport).where(TransactionImport.payout_id == test_payout)
        ).all()

        assert records == []


def test_uploaded_file_is_closed_after_successful_upload(
    client,
    test_payout,
    monkeypatch,
):
    original_close = import_routes.UploadFile.close
    closed = []

    async def tracking_close(upload_file):
        closed.append(upload_file)
        await original_close(upload_file)

    monkeypatch.setattr(
        import_routes.UploadFile,
        "close",
        tracking_close,
    )

    response = client.post(
        f"/payouts/{test_payout}/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                b"entry_id,gross_cents,fee_cents\nch_1,10000,300\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 200
    assert len(closed) == 1


def test_import_rejects_non_integer_payout_id(client):
    response = client.post(
        "/payouts/invalid/imports",
        data={"source": "books"},
        files={
            "file": (
                "books.csv",
                b"entry_id,gross_cents,fee_cents\nch_1,10000,300\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 422
