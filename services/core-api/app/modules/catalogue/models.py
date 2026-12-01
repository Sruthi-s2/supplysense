"""Tables of the catalogue module, in the PostgreSQL schema "catalogue".

A product belongs to one company. The SKU is the company's own code; a buyer may record a supplier's product
under the supplier's SKU, which is how a connected PO line finds the same product in the supplier's catalogue.
Stock on hand goes up when goods are received (purchasing) and down when they are shipped (sales); it may go
below zero (back-ordered), which the catalogue page shows.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base

SCHEMA = "catalogue"


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("company_id", "sku"),
        CheckConstraint("unit_price >= 0", name="unit_price_positive"),
        CheckConstraint("reorder_level IS NULL OR reorder_level >= 0", name="reorder_level_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_format"),
        Index(None, "company_id", "name"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str] = mapped_column(String(20), server_default="each")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))  # list price; an order line may agree another
    currency: Mapped[str] = mapped_column(String(3), server_default="USD")
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    stock_on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 3), server_default=text("0"))
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)  # warn at or below this
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
