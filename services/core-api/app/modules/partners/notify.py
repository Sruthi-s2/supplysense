"""Emails about connection requests: to the receiver when a request arrives, to the sender when it is answered.

Only the company's owners and admins are told (they are the ones who may answer). The email carries no link:
people sign in to SupplySense as usual and answer on the Partners page, where a banner and a menu badge wait.
Locally the mail goes to Mailpit; email being off or unreachable never blocks the request itself.
"""

import uuid

from sqlalchemy import Connection

from app.modules.companies.public import manager_emails
from app.shared.email import send_email
from app.shared.tenancy import on_behalf_of


def _tell(db: Connection, company_id: uuid.UUID, *, subject: str, body: str, sender_name: str) -> list[str]:
    with on_behalf_of(db, company_id):
        recipients = manager_emails(db, company_id)
    return [to for to in recipients if send_email(to=to, subject=subject, body=body, sender_name=sender_name)]


def request_received(db: Connection, *, to_company_id: uuid.UUID, from_name: str, message: str | None) -> list[str]:
    note = f'\nTheir message: "{message}"\n' if message else ""
    body = (
        f"Hello,\n\n{from_name} wants to connect with your company on SupplySense.\n{note}\n"
        "Sign in to SupplySense and open Partners to accept or decline the request.\n\n"
        "You get this email because you are an owner or admin of your company on SupplySense.\n"
    )
    return _tell(db, to_company_id, subject=f"{from_name} wants to connect on SupplySense",
                 body=body, sender_name=from_name)


def request_answered(db: Connection, *, to_company_id: uuid.UUID, by_name: str, accepted: bool) -> list[str]:
    if accepted:
        subject = f"{by_name} accepted your connection request"
        detail = f"You are now connected with {by_name}. They appear as a connected partner on your Partners page."
    else:
        subject = f"{by_name} declined your connection request"
        detail = f"{by_name} declined your request. They stay an offline partner; you can send a new request later."
    body = (f"Hello,\n\n{detail}\n\nYou get this email because you are an owner or admin of your company "
            "on SupplySense.\n")
    return _tell(db, to_company_id, subject=subject, body=body, sender_name=by_name)
