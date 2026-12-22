def calculate_net_amount(gross_cents: int, fee_cents: int) -> int:

    if fee_cents < 0:
        raise ValueError("Fee cannot be negative")

    return gross_cents - fee_cents


def calculate_payout_difference(expected_cents: int, actual_cents: int) -> int:

    return actual_cents - expected_cents
