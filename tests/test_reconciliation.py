import pytest

from app.domain.models import Transaction
from app.domain.reconciliation import (
    calculate_net_amount,
    calculate_payout_difference,
    calculate_total_net,
    index_transactions,
    find_transaction_issues,
    reconcile_payout,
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


def test_index_transactions():
    transactions = [Transaction("ch_1", 10000, 300), Transaction("ch_2", 6000, 180)]

    result = index_transactions(transactions)

    assert len(result) == 2
    assert result["ch_1"] == transactions[0]


def test_identical_duplicate():
    transactions = [Transaction("ch_1", 10000, 300), Transaction("ch_1", 10000, 300)]

    result = index_transactions(transactions)

    assert len(result) == 1


def test_conflicting_duplicate():
    transactions = [Transaction("ch_1", 10000, 300), Transaction("ch_1", 9000, 300)]

    with pytest.raises(ValueError):
        index_transactions(transactions)


def test_matching_transactions():
    books = [Transaction("ch_1", 10000, 300)]

    providers = [Transaction("ch_1", 10000, 300)]

    result = find_transaction_issues(books, providers)

    assert result == []


def test_missing_in_provider():
    books = [Transaction("ch_1", 10000, 300)]

    providers = []

    result = find_transaction_issues(books, providers)

    assert len(result) == 1
    assert result[0].entry_id == "ch_1"
    assert result[0].reason == "missing_in_provider"
    assert result[0].book_transaction == books[0]
    assert result[0].provider_transaction is None


def test_missing_in_books():
    books = []

    providers = [Transaction("ch_1", 10000, 300)]

    result = find_transaction_issues(books, providers)

    assert len(result) == 1
    assert result[0].entry_id == "ch_1"
    assert result[0].reason == "missing_in_books"
    assert result[0].book_transaction is None
    assert result[0].provider_transaction == providers[0]


def test_gross_mismatch():
    books = [Transaction("ch_1", 10000, 300)]

    providers = [Transaction("ch_1", 11000, 300)]

    result = find_transaction_issues(books, providers)

    assert len(result) == 1
    assert result[0].entry_id == "ch_1"
    assert result[0].reason == "gross_mismatch"
    assert result[0].book_transaction == books[0]
    assert result[0].provider_transaction == providers[0]


def test_fee_mismatch():
    books = [Transaction("ch_1", 10000, 200)]

    providers = [Transaction("ch_1", 10000, 300)]

    result = find_transaction_issues(books, providers)

    assert len(result) == 1
    assert result[0].entry_id == "ch_1"
    assert result[0].reason == "fee_mismatch"
    assert result[0].book_transaction == books[0]
    assert result[0].provider_transaction == providers[0]


def test_gross_and_fee_mismatch():
    books = [Transaction("ch_1", 10000, 200)]

    providers = [Transaction("ch_1", 11000, 300)]

    result = find_transaction_issues(books, providers)

    assert len(result) == 2
    assert {issue.reason for issue in result} == {"gross_mismatch", "fee_mismatch"}


def test_successful_reconciliation():
    books = [Transaction("ch_1", 10000, 300)]

    providers = [Transaction("ch_1", 10000, 300)]

    result = reconcile_payout(
        books=books, providers=providers, actual_payout_cents=9700
    )

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 9700
    assert result.actual_payout_cents == 9700
    assert result.payout_difference_cents == 0
    assert result.transaction_issues == []
    assert result.status == "reconciled"


def test_bank_payout_mismatch():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 10000, 300)]

    result = reconcile_payout(books, providers, 9600)

    assert result.payout_difference_cents == -100
    assert result.transaction_issues == []
    assert result.status == "unreconciled"


def test_transaction_mismatch_with_correct_payout():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 9000, 300)]

    result = reconcile_payout(books, providers, 8700)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 8700
    assert result.payout_difference_cents == 0
    assert len(result.transaction_issues) == 1
    assert result.status == "unreconciled"


def test_transaction_and_payout_mismatch():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 9000, 300)]

    result = reconcile_payout(books, providers, 8600)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 8700
    assert result.payout_difference_cents == -100
    assert len(result.transaction_issues) == 1
    assert result.status == "unreconciled"


def test_identical_duplicate_transactions():
    books = [
        Transaction("ch_1", 10000, 300),
        Transaction("ch_1", 10000, 300),
    ]

    providers = [
        Transaction("ch_1", 10000, 300),
        Transaction("ch_1", 10000, 300),
    ]

    result = reconcile_payout(books, providers, 9700)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 9700
    assert result.payout_difference_cents == 0
    assert result.transaction_issues == []
    assert result.status == "reconciled"


@pytest.mark.parametrize("side", ["books", "providers"])
def test_conflicting_duplicate_transactions(side):
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 10000, 300)]

    if side == "books":
        books.append(Transaction("ch_1", 9000, 300))
    else:
        providers.append(Transaction("ch_1", 9000, 300))

    with pytest.raises(ValueError):
        reconcile_payout(books, providers, 9700)


def test_empty_transaction_lists():
    result = reconcile_payout([], [], 0)

    assert result.books_net_cents == 0
    assert result.provider_net_cents == 0
    assert result.actual_payout_cents == 0
    assert result.payout_difference_cents == 0
    assert result.transaction_issues == []
    assert result.status == "reconciled"


def test_reconciliation_missing_in_provider():
    books = [Transaction("ch_1", 10000, 300)]
    providers = []

    result = reconcile_payout(books, providers, 0)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 0
    assert result.payout_difference_cents == 0
    assert len(result.transaction_issues) == 1
    assert result.transaction_issues[0].entry_id == "ch_1"
    assert result.transaction_issues[0].reason == "missing_in_provider"
    assert result.status == "unreconciled"


def test_reconciliation_missing_in_books():
    books = []
    providers = [Transaction("ch_1", 10000, 300)]

    result = reconcile_payout(books, providers, 9700)

    assert result.books_net_cents == 0
    assert result.provider_net_cents == 9700
    assert result.payout_difference_cents == 0
    assert len(result.transaction_issues) == 1
    assert result.transaction_issues[0].entry_id == "ch_1"
    assert result.transaction_issues[0].reason == "missing_in_books"
    assert result.status == "unreconciled"


def test_reconciliation_fee_mismatch():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 10000, 500)]

    result = reconcile_payout(books, providers, 9500)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 9500
    assert result.payout_difference_cents == 0
    assert len(result.transaction_issues) == 1
    assert result.transaction_issues[0].reason == "fee_mismatch"
    assert result.status == "unreconciled"


def test_reconciliation_gross_and_fee_mismatch():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 9000, 500)]

    result = reconcile_payout(books, providers, 8500)

    assert result.books_net_cents == 9700
    assert result.provider_net_cents == 8500
    assert result.payout_difference_cents == 0
    assert len(result.transaction_issues) == 2

    reasons = {issue.reason for issue in result.transaction_issues}

    assert reasons == {"gross_mismatch", "fee_mismatch"}
    assert result.status == "unreconciled"


def test_bank_payout_overpayment():
    books = [Transaction("ch_1", 10000, 300)]
    providers = [Transaction("ch_1", 10000, 300)]

    result = reconcile_payout(books, providers, 9800)

    assert result.payout_difference_cents == 100
    assert result.transaction_issues == []
    assert result.status == "unreconciled"


def test_multiple_transactions_reconciliation():
    books = [
        Transaction("ch_1", 10000, 300),
        Transaction("ch_2", 5000, 150),
    ]

    providers = [
        Transaction("ch_2", 5000, 150),
        Transaction("ch_1", 10000, 300),
    ]

    result = reconcile_payout(books, providers, 14550)

    assert result.books_net_cents == 14550
    assert result.provider_net_cents == 14550
    assert result.payout_difference_cents == 0
    assert result.transaction_issues == []
    assert result.status == "reconciled"
