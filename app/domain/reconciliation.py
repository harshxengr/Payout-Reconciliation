from app.domain.models import Transaction, ReconciliationIssue, ReconciliationReport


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


def index_transactions(transactions: list[Transaction]) -> dict[str, Transaction]:

    indexed = {}

    for txn in transactions:
        existing = indexed.get(txn.entry_id)

        if existing is not None and existing != txn:
            raise ValueError(f"Conflicting duplicate transaction: {txn.entry_id}")

        indexed[txn.entry_id] = txn

    return indexed


def find_transaction_issues(
    books: list[Transaction], providers: list[Transaction]
) -> list[ReconciliationIssue]:

    book_index = index_transactions(books)
    provider_index = index_transactions(providers)

    all_ids = book_index.keys() | provider_index.keys()

    issues = []

    for entry_id in all_ids:
        book_transaction = book_index.get(entry_id)
        provider_transaction = provider_index.get(entry_id)

        if book_transaction is not None and provider_transaction is None:
            issues.append(
                ReconciliationIssue(
                    entry_id=entry_id,
                    reason="missing_in_provider",
                    book_transaction=book_transaction,
                    provider_transaction=None,
                )
            )

            continue

        if book_transaction is None and provider_transaction is not None:
            issues.append(
                ReconciliationIssue(
                    entry_id=entry_id,
                    reason="missing_in_books",
                    book_transaction=None,
                    provider_transaction=provider_transaction,
                )
            )

            continue

        if book_transaction is not None and provider_transaction is not None:
            if book_transaction.gross_cents != provider_transaction.gross_cents:
                issues.append(
                    ReconciliationIssue(
                        entry_id=entry_id,
                        reason="gross_mismatch",
                        book_transaction=book_transaction,
                        provider_transaction=provider_transaction,
                    )
                )

            if book_transaction.fee_cents != provider_transaction.fee_cents:
                issues.append(
                    ReconciliationIssue(
                        entry_id=entry_id,
                        reason="fee_mismatch",
                        book_transaction=book_transaction,
                        provider_transaction=provider_transaction,
                    )
                )

    return issues


def reconcile_payout(
    books: list[Transaction], providers: list[Transaction], actual_payout_cents: int
) -> ReconciliationReport:

    unique_books = list(index_transactions(books).values())
    unique_providers = list(index_transactions(providers).values())

    books_net_cents = calculate_total_net(unique_books)
    provider_net_cents = calculate_total_net(unique_providers)

    transaction_issues = find_transaction_issues(unique_books, unique_providers)

    payout_difference_cents = calculate_payout_difference(
        expected_cents=provider_net_cents, actual_cents=actual_payout_cents
    )

    if not transaction_issues and payout_difference_cents == 0:
        status = "reconciled"
    else:
        status = "unreconciled"

    return ReconciliationReport(
        books_net_cents=books_net_cents,
        provider_net_cents=provider_net_cents,
        actual_payout_cents=actual_payout_cents,
        payout_difference_cents=payout_difference_cents,
        transaction_issues=transaction_issues,
        status=status,
    )
