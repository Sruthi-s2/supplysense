"""Response shapes of the companies module (what the API sends back)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    email: str | None
    name: str | None


class MyCompany(BaseModel):
    alias: str
    name: str
    roles: list[str]


class MeResponse(BaseModel):
    """Who I am and where I can work. Used by the web app right after login (company switcher)."""

    user: UserOut
    platform_admin: bool
    companies: list[MyCompany]


class PlatformAiSettings(BaseModel):
    """Platform level (platform admin): may the AI agents use a cloud model at all?"""

    cloud_enabled: bool
    provider: str = "Cloud model"


class CompanyAiSettings(BaseModel):
    """Company level: what the AI agents use for this company, and who may change it."""

    platform_cloud_enabled: bool  # the platform admin made a cloud model available
    cloud_opt_in: bool            # this company's owner opted in
    company_name: str = ""
    use_cloud: bool               # both: the AI agents may use the cloud model
    provider: str
    can_change: bool              # owners and admins of this company


class CloudOptIn(BaseModel):
    cloud_opt_in: bool


class MyRolesInCompany(BaseModel):
    """My roles in the company named in the URL."""

    company: MyCompany
    user: UserOut


# Team & roles (owners and admins) -------------------------------------------------------
RoleName = Literal["owner", "admin", "ar", "ap", "buyer", "sales", "viewer"]


class TeamMember(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    roles: list[str]
    is_you: bool


class RoleLimit(BaseModel):
    """A company's adjustable limit of one role, e.g. buyer / po_approval_limit."""

    role: str
    setting: str
    label: str
    unit: Literal["amount", "percent"]
    value: Decimal
    default: Decimal


class TeamOut(BaseModel):
    members: list[TeamMember]
    limits: list[RoleLimit]
    can_manage: bool


class RolesIn(BaseModel):
    roles: list[RoleName] = Field(max_length=7)  # empty = remove the person from the company


class InviteIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    roles: list[RoleName] = Field(min_length=1, max_length=7)


class InviteOut(BaseModel):
    team: TeamOut
    email_sent: bool  # False when the person already had a sign-in (they just see the company next time)


class LimitIn(BaseModel):
    value: Decimal = Field(ge=0, max_digits=14, decimal_places=2)


# Platform: companies (platform admins) --------------------------------------------------
class PlatformCompany(BaseModel):
    alias: str
    name: str
    status: Literal["active", "suspended"]
    members: int
    cloud_ai_opt_in: bool
    created_at: datetime


class CompanyStatusIn(BaseModel):
    status: Literal["active", "suspended"]


# Demo requests and onboarding (no self sign-up) ----------------------------------------
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
TeamSize = Literal["1-10", "11-50", "51-200", "200+"]


class DemoRequestIn(BaseModel):
    """The public "Request a demo" form. "website" is a hidden field people never see: bots fill it in."""

    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)
    company_name: str = Field(min_length=1, max_length=200)
    job_title: str | None = Field(default=None, max_length=200)
    team_size: TeamSize | None = None
    message: str | None = Field(default=None, max_length=2000)
    website: str | None = Field(default=None, max_length=200)


class DemoRequestReceived(BaseModel):
    received: bool = True


class DemoRequestOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    company_name: str
    job_title: str | None
    team_size: str | None
    message: str | None
    status: Literal["new", "contacted", "onboarded", "declined"]
    company_alias: str | None
    created_at: datetime


class DemoRequestStatusIn(BaseModel):
    status: Literal["new", "contacted", "declined"]  # "onboarded" is set by onboarding itself


class OnboardIn(BaseModel):
    """Platform admin: create a company and invite its first owner."""

    name: str = Field(min_length=2, max_length=200)
    alias: str = Field(min_length=3, max_length=63, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    owner_name: str = Field(min_length=1, max_length=200)
    owner_email: str = Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)
    demo_request_id: uuid.UUID | None = None


class OnboardOut(BaseModel):
    company: PlatformCompany
    email_sent: bool  # False when the owner already had a sign-in (they simply see the new company)
