import csv
from pathlib import Path

from app.domain.models import Transaction


def load_transactions(file_path: str | Path) -> list[Transaction]:

    transactions = []

    with open(file_path, mode="r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)

        for row in reader:
            transaction = Transaction(
                entry_id=row["entry_id"],
                gross_cents=int(row["gross_cents"]),
                fee_cents=int(row["fee_cents"]),
            )

            transactions.append(transaction)

    return transactions
