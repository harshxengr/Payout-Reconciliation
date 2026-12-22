from app.domain.models import Transaction


def calculate_net_amount(gross_cents: int, fee_cents: int) -> int:

    if fee_cents < 0:
        raise ValueError("Fee cannot be negative")

    return gross_cents - fee_cents


def calculate_payout_difference(expected_cents: int, actual_cents: int) -> int:

    return actual_cents - expected_cents


def calculate_total_net(transactions: list[Transaction]) -> int:

    total_net = 0

    for txn in transactions:
        total_net += calculate_net_amount(
            gross_cents=txn.gross_cents, fee_cents=txn.fee_cents
        )

    return total_net
