import json
from dataclasses import asdict

from app.domain.reconciliation import reconcile_payout
from app.ingestion.csv_reader import load_transactions


def test_csv_to_reconciliation_report(tmp_path):
    books_file = tmp_path / "books.csv"
    provider_file = tmp_path / "provider.csv"

    csv_content = (
        "entry_id,gross_cents,fee_cents\nch_1,10000,300\nch_2,6000,180\nre_1,-2000,0\n"
    )

    books_file.write_text(csv_content, encoding="utf-8")
    provider_file.write_text(csv_content, encoding="utf-8")

    books = load_transactions(books_file)
    providers = load_transactions(provider_file)

    report = reconcile_payout(books, providers, 13420)

    result = json.loads(json.dumps(asdict(report)))

    assert result["books_net_cents"] == 13520
    assert result["provider_net_cents"] == 13520
    assert result["actual_payout_cents"] == 13420
    assert result["payout_difference_cents"] == -100
    assert result["transaction_issues"] == []
    assert result["status"] == "unreconciled"
