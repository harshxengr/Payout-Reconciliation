import pytest

from app.domain.reconciliation import calculate_net_amount, calculate_payout_difference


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
