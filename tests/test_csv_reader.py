import pytest

from app.domain.models import Transaction
from app.ingestion.csv_reader import load_transactions
from app.ingestion.exceptions import CSVValidationError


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


def test_invalid_gross_amount(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\nch_1,abc,300\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 2
    assert "Gross amount" in str(exc.value)


def test_invalid_fee_amount(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,abc\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 2
    assert "Fee must be an integer" in str(exc.value)


def test_negative_fee_amount(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\nch_1,10000,-300\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 2
    assert "Fee cannot be negative" in str(exc.value)


def test_empty_transaction_id(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\n,10000,300\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 2
    assert "Entry ID cannot be empty" in str(exc.value)


def test_missing_csv_column(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents\nch_1,10000\n", encoding="utf-8")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 1
    assert "Invalid CSV columns" in str(exc.value)


def test_extra_csv_column(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents,status\nch_1,10000,300,paid\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 1
    assert "Invalid CSV columns" in str(exc.value)


def test_duplicate_csv_header(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text(
        "entry_id,gross_cents,fee_cents,fee_cents\nch_1,10000,300,300\n"
    )

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 1
    assert "Invalid CSV columns" in str(exc.value)


def test_missing_value_in_row(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\nch_1,10000\n")

    with pytest.raises(CSVValidationError) as exc:
        load_transactions(file_path)

    assert exc.value.row_number == 2
    assert "Incorrect number of columns" in str(exc.value)


def test_valid_negative_gross_amount(tmp_path):
    file_path = tmp_path / "transactions.csv"

    file_path.write_text("entry_id,gross_cents,fee_cents\nre_1,-2000,0\n")

    result = load_transactions(file_path)

    assert len(result) == 1
    assert result[0].entry_id == "re_1"
    assert result[0].gross_cents == -2000
    assert result[0].fee_cents == 0
