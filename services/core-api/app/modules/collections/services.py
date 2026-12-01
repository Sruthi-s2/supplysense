"""Business rules of the collections module: who still owes what, and when to remind them.

Reminder schedule for an issued, unpaid customer invoice (days from the due date):
    before_due  3 days before   ·   due  on the due date   ·   overdue_7 / overdue_14 / overdue_30  days late

Each run sends at most one reminder per invoice: the latest stage reached that has not been sent yet. Stages that
were missed (for example because nobody ran reminders for two weeks) are skipped, so a customer never gets a pile
of messages at once. A stage is never sent twice (unique invoice + stage in the database).

Reminders are emailed to the customer's contact address (partners module) and always recorded. Who may run them
and record payments: AR, owner or admin. Payments from connected customers arrive through SupplySense by
themselves (payables -> sales); payments from offline customers are recorded here.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status

from app.modules.collections import repositories
from app.modules.collections.schemas import ReceivableOut, ReceivablesOut, ReminderOut, RunResultOut
from app.modules.partners.public import get_partner
from app.modules.sales.public import OpenInvoice, PaymentRefused, invoice_history, open_invoices, record_customer_payment
from app.shared.auth import CompanyContext
from app.shared import ml_client
from app.shared.email import send_email
from app.shared.tenancy import current_context

AR_ROLES = ("ar", "owner", "admin")
SCHEDULE = [("before_due", -3), ("due", 0), ("overdue_7", 7), ("overdue_14", 14), ("overdue_30", 30)]
ORDER = {stage: index for index, (stage, _) in enumerate(SCHEDULE)}
BUCKETS = ["not_due", "days_1_7", "days_8_14", "days_15_30", "days_over_30"]


def stage_reached(days_from_due: int) -> str | None:
    """The latest reminder stage reached this many days after (negative: before) the due date."""
    reached = [stage for stage, from_day in SCHEDULE if days_from_due >= from_day]
    return reached[-1] if reached else None


def bucket(days_from_due: int) -> str:
    if days_from_due <= 0:
        return "not_due"
    return "days_1_7" if days_from_due <= 7 else "days_8_14" if days_from_due <= 14 \
        else "days_15_30" if days_from_due <= 30 else "days_over_30"


def _next(invoice: OpenInvoice, sent: list[str]) -> tuple[str | None, date | None]:
    """The next stage that will be sent for this invoice, and from which day."""
    last = max((ORDER[stage] for stage in sent), default=-1)
    for stage, from_day in SCHEDULE[last + 1:]:
        return stage, invoice.due_date + timedelta(days=from_day)
    return None, None


# Reading -------------------------------------------------------------------

def receivables(company: CompanyContext, as_of: date | None) -> ReceivablesOut:
    as_of = as_of or date.today()
    invoices = open_invoices(company.connection)
    reminders = repositories.sent_stages(company.connection, [invoice.id for invoice in invoices])
    items, buckets = [], {name: Decimal(0) for name in BUCKETS}
    for invoice in invoices:
        days = (as_of - invoice.due_date).days
        sent = reminders.get(invoice.id, [])
        next_stage, next_on = _next(invoice, [r.stage for r in sent])
        buckets[bucket(days)] += invoice.outstanding
        items.append(ReceivableOut(
            invoice_id=invoice.id, number=invoice.number, partner_id=invoice.partner_id,
            customer_name=invoice.customer_name, customer_reference=invoice.customer_reference,
            connected=invoice.connected, currency=invoice.currency, invoice_date=invoice.invoice_date,
            due_date=invoice.due_date, total=invoice.total, credit_amount=invoice.credit_amount,
            paid_amount=invoice.paid_amount, outstanding=invoice.outstanding, days_overdue=days, bucket=bucket(days),
            last_reminder_stage=sent[-1].stage if sent else None, last_reminder_at=sent[-1].created_at if sent else None,
            next_stage=next_stage, next_reminder_on=next_on,
        ))
    total = sum((item.outstanding for item in items), Decimal(0))
    risk = _late_risk(company, items)
    return ReceivablesOut(as_of=as_of, total_outstanding=total, overdue_outstanding=total - buckets["not_due"],
                          buckets=buckets, invoices=items, risk_model=risk)


def _late_risk(company: CompanyContext, items: list[ReceivableOut]):
    """Ask the ML service how likely each open invoice is to be paid late, from this company's own history only.
    Advisory: shown to people, never used to act automatically. Nothing is shown if the service is unavailable."""
    answer = ml_client.predict_payment_delay(str(company.company_id), invoice_history(company.connection),
                                             [str(item.invoice_id) for item in items])
    if not answer or not answer.get("model"):
        return None
    for item in items:
        prediction = answer["predictions"].get(str(item.invoice_id))
        if prediction:
            item.late_risk, item.late_risk_reason = prediction["probability"], prediction["reason"]
    return answer["model"]


# Sending reminders ---------------------------------------------------------

def run_reminders(company: CompanyContext, as_of: date | None) -> RunResultOut:
    company.require_role(*AR_ROLES)
    as_of = as_of or date.today()
    sent = send_due_reminders(company.connection, company.name, as_of, created_by=company.principal.user_id)
    return RunResultOut(as_of=as_of, sent=[ReminderOut.model_validate(row) for row in sent])


def send_due_reminders(connection, company_name: str, as_of: date, *, created_by: uuid.UUID | None) -> list:
    """For the current company: send each open invoice's latest due stage, if not sent yet. Also used by the job."""
    invoices = open_invoices(connection)
    already = repositories.sent_stages(connection, [invoice.id for invoice in invoices])
    sent = []
    for invoice in invoices:
        days = (as_of - invoice.due_date).days
        stage = stage_reached(days)
        done = [row.stage for row in already.get(invoice.id, [])]
        if stage is None or stage in done or any(ORDER[s] > ORDER[stage] for s in done):
            continue
        customer = get_partner(connection, invoice.partner_id)
        email = customer.contact_email if customer else None
        subject, body = _message(company_name, invoice, stage, days)
        delivered = bool(email) and send_email(to=email, subject=subject, body=body, sender_name=company_name)
        sent.append(repositories.add_reminder(connection, {
            "company_id": current_context(connection)[0], "invoice_id": invoice.id, "invoice_number": invoice.number,
            "partner_id": invoice.partner_id, "customer_name": invoice.customer_name, "stage": stage,
            "days_from_due": days, "amount_due": invoice.outstanding, "currency": invoice.currency,
            "delivery": "email" if delivered else ("not_sent" if email else "no_email"),
            "sent_to": email, "subject": subject, "body": body, "created_by": created_by,
        }))
    return sent


def _message(company_name: str, invoice: OpenInvoice, stage: str, days: int) -> tuple[str, str]:
    amount = f"{invoice.currency} {invoice.outstanding:,.2f}"
    due = invoice.due_date.strftime("%d %b %Y")
    reference = f" (your reference {invoice.customer_reference})" if invoice.customer_reference else ""
    if stage == "before_due":
        subject = f"Invoice {invoice.number} is due on {due}"
        opening = f"A friendly note that invoice {invoice.number}{reference} for {amount} is due on {due}."
    elif stage == "due":
        subject = f"Invoice {invoice.number} is due today"
        opening = f"Invoice {invoice.number}{reference} for {amount} is due today ({due})."
    else:
        subject = f"Invoice {invoice.number} is {days} days overdue"
        opening = (f"Invoice {invoice.number}{reference} for {amount} was due on {due} and is now {days} days overdue. "
                   "Please arrange payment, or tell us if something is wrong with the invoice.")
    body = (f"Dear {invoice.customer_name},\n\n{opening}\n\nIf you have already paid, thank you, and please ignore "
            f"this message.\n\nKind regards,\n{company_name}\n")
    return subject, body


# Payments from offline customers -------------------------------------------

def record_payment(company: CompanyContext, invoice_id: uuid.UUID, amount: Decimal) -> dict:
    company.require_role(*AR_ROLES)
    try:
        new_status = record_customer_payment(company.connection, invoice_id, amount)
    except PaymentRefused as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, str(refused)) from None
    return {"invoice_id": invoice_id, "status": new_status}
