"""Tables of the companies module, in the PostgreSQL schema "companies".

Login identity (password, MFA) stays in Keycloak. These tables hold what SupplySense itself needs:
which companies exist, who belongs to which company, and with which roles (ADR 0003).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base

SCHEMA = "companies"


class Role(str, enum.Enum):
    """Fixed list of business roles (ADR 0003). Each company can adjust their settings, not invent new roles."""

    OWNER = "owner"
    ADMIN = "admin"
    AR = "ar"            # accounts receivable: invoices out, collections
    AP = "ap"            # accounts payable: supplier invoices, payments out
    BUYER = "buyer"      # purchase orders
    SALES = "sales"      # customers' orders: accept, ship
    VIEWER = "viewer"    # read only


class CompanyStatus(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class MembershipStatus(str, enum.Enum):
    ACTIVE = "active"
    INVITED = "invited"
    REMOVED = "removed"


def _in_list(column: str, enum_cls: type[enum.Enum]) -> str:
    values = ", ".join(f"'{member.value}'" for member in enum_cls)
    return f"{column} IN ({values})"


class Company(Base):
    """A business using SupplySense (a tenant). Matches one Keycloak organization."""

    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(_in_list("status", CompanyStatus), name="status_allowed"),
        CheckConstraint("alias ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="alias_format"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    keycloak_org_id: Mapped[str] = mapped_column(String(64), unique=True)
    alias: Mapped[str] = mapped_column(String(63), unique=True)  # used in URLs: /companies/ember-roasters/...
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), server_default=CompanyStatus.ACTIVE.value)
    # The owner's choice to let the AI agents use a cloud model (only if the platform admin made one available).
    cloud_ai_opt_in: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PlatformSetting(Base):
    """A platform-wide switch, e.g. whether a cloud AI model may be used at all. No company data in here."""

    __tablename__ = "platform_settings"
    __table_args__ = {"schema": SCHEMA}

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """A person. The id is the Keycloak user id (the "sub" claim in the token)."""

    __tablename__ = "users"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Membership(Base):
    """One role of one person in one company. A person can hold several roles in the same company."""

    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("company_id", "user_id", "role"),
        CheckConstraint(_in_list("role", Role), name="role_allowed"),
        CheckConstraint(_in_list("status", MembershipStatus), name="status_allowed"),
        Index(None, "user_id"),  # fast "which companies does this person belong to?" (/me)
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.companies.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.users.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=MembershipStatus.ACTIVE.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class RoleSetting(Base):
    """A company's adjustment to one role, for example AR may issue credit notes up to 500 without approval."""

    __tablename__ = "role_settings"
    __table_args__ = (
        CheckConstraint(_in_list("role", Role), name="role_allowed"),
        {"schema": SCHEMA},
    )

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.companies.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    setting: Mapped[str] = mapped_column(String(100), primary_key=True)  # e.g. "credit_note_limit"
    value: Mapped[dict] = mapped_column(JSONB)                           # e.g. {"amount": 500, "currency": "USD"}
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class DirectoryEntry(Base):
    """A company's public business card: only its SupplySense ID (alias) and name.

    Lets one company find another to connect with, without seeing any of its data. Not filtered by
    row-level security on purpose, and kept in step with companies.companies by a database trigger
    (migration 0004); the app account can only read it.
    """

    __tablename__ = "directory"
    __table_args__ = {"schema": SCHEMA}

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.companies.id", ondelete="CASCADE"), primary_key=True
    )
    alias: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DemoRequestStatus(str, enum.Enum):
    NEW = "new"
    CONTACTED = "contacted"
    ONBOARDED = "onboarded"
    DECLINED = "declined"


class DemoRequest(Base):
    """A business asking for a demo on the public website (there is no self sign-up).

    Anyone may add one; only a platform admin may read or change them (row-level security, migration 0017).
    When the platform admin onboards the business, company_alias names the company that was created.
    """

    __tablename__ = "demo_requests"
    __table_args__ = (
        CheckConstraint(_in_list("status", DemoRequestStatus), name="status_allowed"),
        Index(None, "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    company_name: Mapped[str] = mapped_column(String(200))
    job_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    team_size: Mapped[str | None] = mapped_column(String(20), nullable=True)
    message: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), server_default=DemoRequestStatus.NEW.value)
    company_alias: Mapped[str | None] = mapped_column(String(63), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
