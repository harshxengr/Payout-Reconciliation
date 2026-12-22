from dataclasses import dataclass


@dataclass(frozen=True)
class Transaction:
    entry_id: str
    gross_cents: int
    fee_cents: int
