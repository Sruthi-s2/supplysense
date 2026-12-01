"""Request and response shapes of the catalogue module."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=300)
    unit: str = Field(default="each", min_length=1, max_length=20)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")

    @field_validator("sku", "name", "unit")
    @classmethod
    def strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Cannot be empty")
        return value


class ProductUpdate(BaseModel):
    """Change some fields; the SKU never changes (orders refer to it)."""

    name: str | None = Field(default=None, min_length=1, max_length=300)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    unit_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    active: bool | None = None


class StockCountIn(BaseModel):
    """A stocktake: how many are really on the shelf."""

    on_hand: Decimal = Field(max_digits=14, decimal_places=3)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sku: str
    name: str
    unit: str
    unit_price: Decimal
    currency: str
    active: bool
    stock_on_hand: Decimal
    reorder_level: Decimal | None
    low_stock: bool
    updated_at: datetime
