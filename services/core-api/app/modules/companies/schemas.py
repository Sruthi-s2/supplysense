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


class MyRolesInCompany(BaseModel):
    """My roles in the company named in the URL."""

    company: MyCompany
    user: UserOut
