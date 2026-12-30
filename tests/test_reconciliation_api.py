import pytest


def upload_csv(client, payout_id, source, filename, content):
    """Upload a CSV file through the import API."""
    return client.post(
        f"/payouts/{payout_id}/imports",
        data={"source": source},
        files={
            "file": (
                filename,
                content.encode("utf-8"),
                "text/csv",
            )
        },
    )


def create_test_imports(client, payout_id):
    """Create matching books and provider imports."""
    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    books_response = upload_csv(client, payout_id, "books", "books.csv", csv_content)

    provider_response = upload_csv(
        client, payout_id, "provider", "provider.csv", csv_content
    )

    assert books_response.status_code == 200
    assert provider_response.status_code == 200


def test_create_reconciliation_success(client, test_payout):
    create_test_imports(client, test_payout)

    response = client.post(
        f"/payouts/{test_payout}/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    assert response.status_code == 200

    result = response.json()

    assert result["report_id"] is not None
    assert result["payout_id"] == test_payout
    assert result["books_import_id"] is not None
    assert result["provider_import_id"] is not None

    report = result["report"]

    assert report["books_net_cents"] == 9700
    assert report["provider_net_cents"] == 9700
    assert report["actual_payout_cents"] == 9700
    assert report["payout_difference_cents"] == 0
    assert report["status"] == "reconciled"
    assert report["transaction_issues"] == []


def test_create_reconciliation_without_provider_import_returns_404(client, test_payout):
    csv_content = "entry_id,gross_cents,fee_cents\nch_1,10000,300\n"

    response = upload_csv(
        client,
        test_payout,
        "books",
        "books.csv",
        csv_content,
    )

    assert response.status_code == 200

    reconciliation_response = client.post(
        f"/payouts/{test_payout}/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    assert reconciliation_response.status_code == 404
    assert reconciliation_response.json() == {
        "detail": f"No completed provider import found for payout {test_payout}"
    }


def test_get_saved_reconciliation_report(client, test_payout):
    create_test_imports(client, test_payout)

    create_response = client.post(
        f"/payouts/{test_payout}/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    assert create_response.status_code == 200

    report_id = create_response.json()["report_id"]

    response = client.get(f"/reconciliation-reports/{report_id}")

    assert response.status_code == 200

    result = response.json()

    assert result["report_id"] == report_id
    assert result["payout_id"] == test_payout
    assert result["report"]["status"] == "reconciled"
    assert result["report"]["books_net_cents"] == 9700
    assert result["report"]["provider_net_cents"] == 9700


def test_get_nonexistent_reconciliation_report_returns_404(client):
    response = client.get("/reconciliation-reports/999999")

    assert response.status_code == 404
    assert response.json() == {"detail": "Reconciliation report 999999 not found"}


@pytest.mark.parametrize(
    "invalid_amount",
    [
        "9700",  # String instead of integer
        9700.5,  # Decimal instead of integer
        True,  # Boolean instead of integer
        2**63,  # Above BigInteger maximum
        -(2**63) - 1,  # Below BigInteger minimum
    ],
)
def test_reconciliation_rejects_invalid_actual_payout_amount(
    client,
    invalid_amount,
):
    response = client.post(
        "/payouts/1/reconciliation",
        json={"actual_payout_cents": invalid_amount},
    )

    assert response.status_code == 422


def test_create_reconciliation_for_nonexistent_payout_returns_404(client):
    response = client.post(
        "/payouts/999999/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    assert response.status_code == 404


def test_repeated_reconciliation_creates_separate_reports(
    client,
    test_payout,
):
    create_test_imports(client, test_payout)

    first_response = client.post(
        f"/payouts/{test_payout}/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    second_response = client.post(
        f"/payouts/{test_payout}/reconciliation",
        json={"actual_payout_cents": 9700},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_report = first_response.json()
    second_report = second_response.json()

    assert first_report["report_id"] != second_report["report_id"]
    assert first_report["payout_id"] == second_report["payout_id"]
