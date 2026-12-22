import pytest

from app.domain.models import Transaction
from app.domain.reconciliation import (
    calculate_net_amount,
    calculate_payout_difference,
    calculate_total_net,
)


def test_normal_payment():
    assert calculate_net_amount(10000, 300) == 9700


def test_refund():
    assert calculate_net_amount(-2000, 0) == -2000


def test_negative_fee():
    with pytest.raises(ValueError):
        calculate_net_amount(10000, -300)


def test_normal_payout():
    assert calculate_payout_difference(13520, 13520) == 0


def test_negative_payout():
    assert calculate_payout_difference(13520, 13420) == -100


def test_positive_payout():
    assert calculate_payout_difference(13520, 13620) == 100


def test_calculate_total_net_cents():

    transactions = [
        Transaction(entry_id="ch_1", gross_cents=10000, fee_cents=300),
        Transaction(entry_id="ch_2", gross_cents=6000, fee_cents=180),
        Transaction(entry_id="re_1", gross_cents=-2000, fee_cents=0),
    ]

    result = calculate_total_net(transactions=transactions)

    assert result == 13520


def test_calculate_total_net_cents_empty_list():

    result = calculate_total_net([])

    assert result == 0
