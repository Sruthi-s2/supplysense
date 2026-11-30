"""Request and response shapes of the partners module."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class PartnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    is_customer: bool
    is_supplier: bool
    connection_status: Literal["offline", "invited", "connected"]
    contact_email: str | None
    currency: str
    payment_terms_days: int
    credit_limit: Decimal | None
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime


class PartnerCreate(BaseModel):
    """A new offline partner. Connected partners are created by accepting a connection request."""

    name: str = Field(min_length=1, max_length=200)
    is_customer: bool = False
    is_supplier: bool = False
    contact_email: str | None = Field(default=None, max_length=320, pattern=EMAIL_PATTERN)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty")
        return value

    @model_validator(mode="after")
    def customer_or_supplier(self):
        if not (self.is_customer or self.is_supplier):
            raise ValueError("A partner must be a customer, a supplier, or both")
        return self


class PartnerUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    is_customer: bool | None = None
    is_supplier: bool | None = None
    contact_email: str | None = Field(default=None, max_length=320, pattern=EMAIL_PATTERN)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    status: Literal["active", "archived"] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class CompanyCardOut(BaseModel):
    alias: str
    name: str


class ConnectionCreate(BaseModel):
    """Ask another SupplySense company to connect. as_customer / as_supplier: how you see them."""

    to_alias: str = Field(min_length=1, max_length=63, description="The other company's SupplySense ID")
    as_customer: bool = False
    as_supplier: bool = False
    partner_id: uuid.UUID | None = Field(default=None, description="Link an existing offline partner instead of creating one")
    message: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def customer_or_supplier(self):
        if not (self.as_customer or self.as_supplier):
            raise ValueError("Choose whether they are your customer, your supplier, or both")
        return self


class ConnectionAccept(BaseModel):
    partner_id: uuid.UUID | None = Field(default=None, description="Link an existing offline partner instead of creating one")


class ConnectionOut(BaseModel):
    id: uuid.UUID
    direction: Literal["incoming", "outgoing"]
    other_company: CompanyCardOut
    # How the other company would be your partner, from your side of the deal.
    other_is_customer: bool
    other_is_supplier: bool
    status: Literal["pending", "accepted", "declined", "cancelled"]
    message: str | None
    created_at: datetime
    responded_at: datetime | None
