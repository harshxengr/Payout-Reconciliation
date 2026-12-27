from app.db.models import Merchant, Payout
from app.db.session import SessionLocal

with SessionLocal.begin() as session:

    merchant = Merchant(name="Demo Store")

    session.add(merchant)
    session.flush()

    payout = Payout(
        merchant_id=merchant.id,
        provider="stripe",
        provider_payout_id="po_001",
        currency="USD"
    )

    session.add(payout)
    session.flush()

    merchant_id = merchant.id
    payout_id = payout.id


print("Records inserted successfully")
print("Merchant ID:", merchant_id)
print("Payout ID:", payout_id)