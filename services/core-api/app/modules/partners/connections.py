"""Connection requests between two SupplySense companies (the "connect" request, then accept or decline).

A request belongs to two companies. Each company's partner record is changed only with that company set as
the row-level security context: the other company's record is updated in one clearly marked place,
on_behalf_of(), and only as a result of a request both sides can see.
"""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import Connection, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.modules.companies.public import CompanyCard, company_cards, find_company_card
from app.modules.partners import notify
from app.modules.partners.models import ConnectionRequest, Partner
from app.modules.partners.schemas import CompanyCardOut, ConnectionAccept, ConnectionCreate, ConnectionOut
from app.modules.partners.services import MANAGE_ROLES
from app.shared.auth import CompanyContext
from app.shared.tenancy import on_behalf_of

# Plain rows (column access like request.status), read through the app's connection.
REQUEST = ConnectionRequest.__table__.c
PARTNER = Partner.__table__.c


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Connection request not found")


# Reading -------------------------------------------------------------------

def find_company(company: CompanyContext, alias: str) -> CompanyCardOut:
    card = find_company_card(company.connection, alias)
    if card is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No company with this SupplySense ID")
    return CompanyCardOut(alias=card.alias, name=card.name)


def list_connections(company: CompanyContext) -> list[ConnectionOut]:
    rows = company.connection.execute(
        select(*REQUEST).order_by(ConnectionRequest.created_at.desc())
    ).all()
    others = {r.to_company_id if r.from_company_id == company.company_id else r.from_company_id for r in rows}
    cards = company_cards(company.connection, others)
    return [_out(company.company_id, request, cards) for request in rows]


def _out(our_id: uuid.UUID, request, cards: dict[uuid.UUID, CompanyCard]) -> ConnectionOut:
    outgoing = request.from_company_id == our_id
    other_id = request.to_company_id if outgoing else request.from_company_id
    card = cards.get(other_id)
    return ConnectionOut(
        id=request.id,
        direction="outgoing" if outgoing else "incoming",
        other_company=CompanyCardOut(alias=card.alias, name=card.name) if card else CompanyCardOut(alias="", name="(no longer on SupplySense)"),
        # The sender chose how they see the receiver; the receiver sees the mirror image.
        other_is_customer=request.as_customer if outgoing else request.as_supplier,
        other_is_supplier=request.as_supplier if outgoing else request.as_customer,
        status=request.status,
        message=request.message,
        created_at=request.created_at,
        responded_at=request.responded_at,
    )


def _our_name(company: CompanyContext) -> str:
    card = company_cards(company.connection, {company.company_id}).get(company.company_id)
    return card.name if card else "A company"


def _one(company: CompanyContext, request_id: uuid.UUID):
    request = company.connection.execute(
        select(*REQUEST).where(ConnectionRequest.id == request_id)
    ).first()
    if request is None:
        raise _not_found()
    return request


# Sending -------------------------------------------------------------------

def send_request(company: CompanyContext, data: ConnectionCreate) -> ConnectionOut:
    company.require_role(*MANAGE_ROLES)
    db = company.connection
    target = find_company_card(db, data.to_alias)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No company with this SupplySense ID")
    if target.company_id == company.company_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "You cannot connect with your own company")

    waiting_for_us = db.execute(select(ConnectionRequest.id).where(
        ConnectionRequest.from_company_id == target.company_id,
        ConnectionRequest.to_company_id == company.company_id,
        ConnectionRequest.status == "pending",
    )).first()
    if waiting_for_us:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{target.name} already sent you a request. Accept it instead.")

    # A partner linked to this company is either invited or connected (offline partners have no link).
    existing = db.execute(select(*PARTNER).where(Partner.linked_company_id == target.company_id)).first()
    if existing is not None and existing.connection_status == "connected":
        raise HTTPException(status.HTTP_409_CONFLICT, f"You are already connected with {target.name}")
    if existing is not None and existing.connection_status == "invited":
        raise HTTPException(status.HTTP_409_CONFLICT, f"A request to {target.name} is already waiting")

    flags = {"is_customer": data.as_customer, "is_supplier": data.as_supplier}
    try:
        with db.begin_nested():
            if data.partner_id is not None:
                partner_id = _link_offline_partner(db, data.partner_id, target, flags)
            else:
                # An offline partner with the same name (e.g. after a cancelled or declined request) is reused.
                same_name = db.execute(select(Partner.id).where(
                    Partner.name == target.name, Partner.connection_status == "offline")).scalar_one_or_none()
                if same_name is not None:
                    partner_id = _link_offline_partner(db, same_name, target, flags)
                else:
                    partner_id = db.execute(insert(Partner).values(
                        company_id=company.company_id, name=target.name, linked_company_id=target.company_id,
                        connection_status="invited", **flags,
                    ).returning(Partner.id)).scalar_one()
            request = db.execute(insert(ConnectionRequest).values(
                from_company_id=company.company_id, to_company_id=target.company_id, from_partner_id=partner_id,
                as_customer=data.as_customer, as_supplier=data.as_supplier, message=data.message,
                created_by=company.principal.user_id,
            ).returning(*REQUEST)).one()
    except IntegrityError as error:
        raise _conflict(error, target.name) from error
    notify.request_received(db, to_company_id=target.company_id, from_name=_our_name(company), message=data.message)
    return _out(company.company_id, request, {target.company_id: target})


def _link_offline_partner(db: Connection, partner_id: uuid.UUID, target: CompanyCard, flags: dict) -> uuid.UUID:
    linked = db.execute(
        update(Partner)
        .where(Partner.id == partner_id, Partner.connection_status == "offline", Partner.status == "active")
        .values(linked_company_id=target.company_id, connection_status="invited", updated_at=func.now(), **flags)
        .returning(Partner.id)
    ).scalar_one_or_none()
    if linked is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Offline partner not found")
    return linked


def _conflict(error: IntegrityError, other_name: str) -> HTTPException:
    message = str(error.orig)
    if "uq_partners_company_id_name" in message:
        return HTTPException(status.HTTP_409_CONFLICT,
                             f"You already have a partner called {other_name}. Link it by sending its partner_id.")
    if "uq_connection_requests_pending_pair" in message:
        return HTTPException(status.HTTP_409_CONFLICT, f"A request to {other_name} is already waiting")
    return HTTPException(status.HTTP_409_CONFLICT, "This connection is not possible right now")


# Answering -------------------------------------------------------------------

def accept_request(company: CompanyContext, request_id: uuid.UUID, data: ConnectionAccept) -> ConnectionOut:
    company.require_role(*MANAGE_ROLES)
    db = company.connection
    request = _pending_for(company, request_id, side="receiver")
    sender = company_cards(db, {request.from_company_id}).get(request.from_company_id)
    if sender is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That company is no longer on SupplySense")

    # Our side of the deal is the mirror image of theirs.
    flags = {"is_customer": request.as_supplier, "is_supplier": request.as_customer}
    try:
        with db.begin_nested():
            if data.partner_id is not None:
                _link_offline_partner(db, data.partner_id, sender, flags)
                db.execute(update(Partner).where(Partner.id == data.partner_id).values(connection_status="connected"))
            else:
                existing = db.execute(
                    select(Partner.id).where(Partner.linked_company_id == sender.company_id)
                ).scalar_one_or_none()
                same_name = db.execute(select(Partner.id).where(
                    Partner.name == sender.name, Partner.connection_status == "offline")).scalar_one_or_none()
                if existing is not None:
                    db.execute(update(Partner).where(Partner.id == existing)
                               .values(connection_status="connected", status="active", updated_at=func.now(), **flags))
                elif same_name is not None:  # an offline partner with the same name becomes the connected one
                    _link_offline_partner(db, same_name, sender, flags)
                    db.execute(update(Partner).where(Partner.id == same_name).values(connection_status="connected"))
                else:
                    db.execute(insert(Partner).values(
                        company_id=company.company_id, name=sender.name, linked_company_id=sender.company_id,
                        connection_status="connected", **flags,
                    ))
            request = _answer(db, request.id, "accepted", company)
            with on_behalf_of(db, request.from_company_id):  # the sender's record: connected too
                db.execute(update(Partner).where(Partner.id == request.from_partner_id)
                           .values(connection_status="connected", updated_at=func.now()))
    except IntegrityError as error:
        raise _conflict(error, sender.name) from error
    notify.request_answered(db, to_company_id=sender.company_id, by_name=_our_name(company), accepted=True)
    return _out(company.company_id, request, {sender.company_id: sender})


def decline_request(company: CompanyContext, request_id: uuid.UUID) -> ConnectionOut:
    company.require_role(*MANAGE_ROLES)
    request = _pending_for(company, request_id, side="receiver")
    request = _answer(company.connection, request.id, "declined", company)
    with on_behalf_of(company.connection, request.from_company_id):
        _back_to_offline(company.connection, request.from_partner_id)
    notify.request_answered(company.connection, to_company_id=request.from_company_id,
                            by_name=_our_name(company), accepted=False)
    return _out(company.company_id, request, company_cards(company.connection, {request.from_company_id}))


def cancel_request(company: CompanyContext, request_id: uuid.UUID) -> ConnectionOut:
    company.require_role(*MANAGE_ROLES)
    request = _pending_for(company, request_id, side="sender")
    request = _answer(company.connection, request.id, "cancelled", company)
    _back_to_offline(company.connection, request.from_partner_id)
    return _out(company.company_id, request, company_cards(company.connection, {request.to_company_id}))


def _pending_for(company: CompanyContext, request_id: uuid.UUID, side: str):
    request = _one(company, request_id)
    mine = request.to_company_id if side == "receiver" else request.from_company_id
    if mine != company.company_id:
        raise _not_found()  # only the receiver answers, only the sender cancels
    if request.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is already {request.status}")
    return request


def _answer(db: Connection, request_id: uuid.UUID, new_status: str, company: CompanyContext):
    return db.execute(
        update(ConnectionRequest).where(ConnectionRequest.id == request_id)
        .values(status=new_status, responded_by=company.principal.user_id, responded_at=func.now())
        .returning(*REQUEST)
    ).one()


def _back_to_offline(db: Connection, partner_id: uuid.UUID) -> None:
    db.execute(update(Partner).where(Partner.id == partner_id, Partner.connection_status == "invited")
               .values(connection_status="offline", linked_company_id=None, updated_at=func.now()))
