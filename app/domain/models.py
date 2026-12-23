from dataclasses import dataclass


@dataclass(frozen=True)
class Transaction:
    entry_id: str
    gross_cents: int
    fee_cents: int


@dataclass(frozen=True)
class ReconciliationIssue:
    entry_id: str
    reason: str
    book_transaction: Transaction | None
    provider_transaction: Transaction | None
