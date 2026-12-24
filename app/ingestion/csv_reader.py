import csv
from pathlib import Path

from app.domain.models import Transaction
from app.ingestion.exceptions import CSVValidationError

REQUIRED_COLUMNS = {"entry_id", "gross_cents", "fee_cents"}


def load_transactions(file_path: str | Path) -> list[Transaction]:

    transactions = []

    with open(file_path, mode="r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        headers = reader.fieldnames or []

        if set(headers) != REQUIRED_COLUMNS or len(headers) != len(REQUIRED_COLUMNS):
            raise CSVValidationError(1, "Invalid CSV columns")

        for row in reader:
            row_number = reader.line_num

            if None in row or any(value is None for value in row.values()):
                raise CSVValidationError(row_number, "Incorrect number of columns")

            transaction = parse_transaction_row(row=row, row_number=row_number)

            transactions.append(transaction)

    return transactions


def parse_transaction_row(row: dict[str, str], row_number: int) -> Transaction:

    entry_id = row["entry_id"].strip()

    if not entry_id:
        raise CSVValidationError(row_number, "Entry ID cannot be empty")

    try:
        gross_cents = int(row["gross_cents"])

    except ValueError as exc:
        raise CSVValidationError(row_number, "Gross amount must be an integer") from exc

    try:
        fee_cents = int(row["fee_cents"])

    except ValueError as exc:
        raise CSVValidationError(row_number, "Fee must be an integer") from exc

    if fee_cents < 0:
        raise CSVValidationError(row_number, "Fee cannot be negative")

    return Transaction(entry_id=entry_id, gross_cents=gross_cents, fee_cents=fee_cents)
