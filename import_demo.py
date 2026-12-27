from app.services.import_service import import_transactions

books_result = import_transactions(
    payout_id=1,
    source="books",
    file_path="data/books.csv"
)

provider_result = import_transactions(
    payout_id=1,
    source="provider",
    file_path="data/provider.csv"
)

print(books_result)
print(provider_result)