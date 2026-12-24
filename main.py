import json
from dataclasses import asdict

from app.domain.reconciliation import reconcile_payout
from app.ingestion.csv_reader import load_transactions

books = load_transactions("data/books.csv")
providers = load_transactions("data/provider.csv")

report = reconcile_payout(books, providers, actual_payout_cents=13420)

print(json.dumps(asdict(report), indent=4))
