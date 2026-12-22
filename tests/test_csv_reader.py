from app.domain.models import Transaction
from app.ingestion.csv_reader import load_transactions


def test_load_transactions(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text(
        "entry_id,gross_cents,fee_cents\nch_1,10000,300\nre_1,-2000,0\n",
        encoding="utf-8",
    )

    transactions = load_transactions(file_path)

    assert len(transactions) == 2

    assert transactions[0] == Transaction(
        entry_id="ch_1", gross_cents=10000, fee_cents=300
    )

    assert transactions[1].gross_cents == -2000
