import hashlib
from dataclasses import dataclass
from io import StringIO
from pathlib import Path

from sqlalchemy import func, select

from app.db.models import Payout, TransactionEntry, TransactionImport
from app.db.session import SessionLocal
from app.domain.reconciliation import index_transactions
from app.ingestion.csv_reader import parse_transactions


@dataclass(frozen=True)
class ImportResult:
    import_id: int
    version: int
    row_count: int
    reused: bool


def import_transactions(
    payout_id: int, source: str, file_path: str | Path
) -> ImportResult:

    if source not in ("books", "provider"):
        raise ValueError("Invalid import source")

    path = Path(file_path)

    # Read the file and calculate its hash
    content = path.read_bytes()

    file_hash = hashlib.sha256(content).hexdigest()

    # Parse the same contents that were hashed
    with StringIO(content.decode("utf-8-sig"), newline="") as file:
        transactions = parse_transactions(file)

    # Deduplicate transactions
    unique_transactions = list(index_transactions(transactions).values())

    # Start database transaction
    with SessionLocal.begin() as session:
        # Find and lock the payout
        payout = session.scalar(
            select(Payout).where(Payout.id == payout_id).with_for_update()
        )

        if payout is None:
            raise ValueError("Payout not found")

        # Check whether the file already exists
        existing = session.scalar(
            select(TransactionImport).where(
                TransactionImport.payout_id == payout_id,
                TransactionImport.source == source,
                TransactionImport.file_sha256 == file_hash,
            )
        )

        if existing is not None:
            if existing.status != "completed":
                raise ValueError("Import is not completed")

            return ImportResult(
                import_id=existing.id,
                version=existing.version,
                row_count=existing.row_count,
                reused=True,
            )

        # Get the latest import version
        latest_version = session.scalar(
            select(func.max(TransactionImport.version)).where(
                TransactionImport.payout_id == payout_id,
                TransactionImport.source == source,
            )
        )

        new_version = (latest_version or 0) + 1

        # Create the import record
        import_record = TransactionImport(
            payout_id=payout_id,
            source=source,
            version=new_version,
            file_name=path.name,
            file_sha256=file_hash,
            status="completed",
            row_count=len(unique_transactions),
        )

        session.add(import_record)
        session.flush()

        # Create transaction records
        entries = [
            TransactionEntry(
                import_id=import_record.id,
                entry_id=txn.entry_id,
                gross_cents=txn.gross_cents,
                fee_cents=txn.fee_cents,
            )
            for txn in unique_transactions
        ]

        session.add_all(entries)

        return ImportResult(
            import_id=import_record.id,
            version=new_version,
            row_count=len(entries),
            reused=False,
        )
