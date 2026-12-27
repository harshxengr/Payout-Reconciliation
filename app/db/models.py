from datetime import datetime  # noqa: I001

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    func,
    BigInteger,
    CheckConstraint,
)

from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(String(255), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Payout(Base):
    __tablename__ = "payouts"

    __table_args__ = (
        UniqueConstraint(
            "merchant_id",
            "provider",
            "provider_payout_id",
            name="uq_merchant_provider_payout",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    merchant_id: Mapped[int] = mapped_column(ForeignKey("merchants.id"), nullable=False)

    provider: Mapped[str] = mapped_column(String(50), nullable=False)

    provider_payout_id: Mapped[str] = mapped_column(String(255), nullable=False)

    currency: Mapped[str] = mapped_column(String(3), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TransactionImport(Base):
    __tablename__ = "imports"

    __table_args__ = (
        UniqueConstraint("payout_id", "source", "version", name="uq_import_version"),
        UniqueConstraint(
            "payout_id", "source", "file_sha256", name="uq_import_file_hash"
        ),
        CheckConstraint("source IN ('books', 'provider')", name="ck_import_source"),
        CheckConstraint("version > 0", name="ck_import_version"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'failed')", name="ck_import_status"
        ),
        CheckConstraint("row_count >= 0", name="ck_import_row_count"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    payout_id: Mapped[int] = mapped_column(ForeignKey("payouts.id"), nullable=False)

    source: Mapped[str] = mapped_column(String(20), nullable=False)

    version: Mapped[int] = mapped_column(nullable=False)

    file_name: Mapped[str] = mapped_column(String(255), nullable=False)

    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False)

    row_count: Mapped[int] = mapped_column(nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TransactionEntry(Base):
    __tablename__ = "transaction_entries"

    __table_args__ = (
        UniqueConstraint("import_id", "entry_id", name="uq_import_entry"),
        CheckConstraint("fee_cents >= 0", name="ck_transaction_fee"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id"), nullable=False)

    entry_id: Mapped[str] = mapped_column(String(255), nullable=False)

    gross_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)

    fee_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
