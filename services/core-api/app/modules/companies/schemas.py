"""Response shapes of the companies module (what the API sends back)."""

import uuid

from pydantic import BaseModel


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
