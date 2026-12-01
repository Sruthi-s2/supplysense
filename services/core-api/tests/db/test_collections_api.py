"""Collections through the real app (rolled back): receivables, reminders on schedule, payments."""

import uuid

import pytest
from sqlalchemy import text

from app.modules.collections import services as collections_services
from app.shared.tenancy import set_tenant_context
from tests.db.test_payables_api import (  # noqa: F401  (client and setup are fixtures)
    add_partner,
    add_role,
    as_person,
    base,
    client,
    ember_invoices_po,
    ok,
    sent_po,
    setup,
)

pytestmark = pytest.mark.db


@pytest.fixture
def mailbox(monkeypatch):
    """Capture reminder emails instead of sending them."""
    sent = []

    def fake_send(*, to, subject, body, sender_name):
        sent.append({"to": to, "subject": subject, "body": body, "from": sender_name})
        return True

    monkeypatch.setattr(collections_services, "send_email", fake_send)
    return sent


@pytest.fixture
def blue_door(connection, setup):
    partner = add_partner(connection, setup["ember"], "Blue Door Cafe", customer=True, terms=30)
    connection.execute(text("UPDATE partners.partners SET contact_email = 'accounts@bluedoor.example' WHERE id = :id"),
                       {"id": partner})
    return partner


def issued_invoice(client, demo, partner, invoice_date="2026-10-01", amount="110"):
    """Ember sells to an offline customer and issues the invoice. Due 30 days later."""
    dana, priya = as_person(demo, "dana", "ember"), as_person(demo, "priya", "ember")
    body = {"partner_id": str(partner), "customer_reference": "Phone order",
            "lines": [{"description": "House blend", "quantity": "1", "unit": "bag", "unit_price": amount}]}
    order = ok(client.post(f"{base(demo, 'ember')}/sales-orders", json=body, headers=dana), 201)
    so = f"{base(demo, 'ember')}/sales-orders/{order['id']}"
    ok(client.post(f"{so}/ship", headers=dana))
    invoice = ok(client.post(f"{so}/invoice", json={"invoice_date": invoice_date}, headers=priya), 201)
    return ok(client.post(f"{base(demo, 'ember')}/customer-invoices/{invoice['id']}/issue", headers=priya))


def collections(demo, rest=""):
    return f"{base(demo, 'ember')}/collections{rest}"


def test_reminders_follow_the_schedule_and_never_repeat(client, setup, blue_door, mailbox):
    dana = as_person(setup, "dana", "ember")  # AR at Ember
    invoice = issued_invoice(client, setup, blue_door)
    assert invoice["due_date"] == "2026-10-31"

    early = ok(client.post(collections(setup, "/reminders/run?as_of=2026-10-20"), headers=dana))
    assert early["sent"] == []  # more than 3 days before the due date

    before = ok(client.post(collections(setup, "/reminders/run?as_of=2026-10-29"), headers=dana))
    [reminder] = before["sent"]
    assert (reminder["stage"], reminder["days_from_due"], reminder["delivery"]) == ("before_due", -2, "email")
    assert mailbox[0]["to"] == "accounts@bluedoor.example" and "due on 31 Oct 2026" in mailbox[0]["subject"]
    assert "Phone order" in mailbox[0]["body"] and mailbox[0]["from"] == "Ember Roasters (test)"

    assert ok(client.post(collections(setup, "/reminders/run?as_of=2026-10-30"), headers=dana))["sent"] == []

    late = ok(client.post(collections(setup, "/reminders/run?as_of=2026-11-20"), headers=dana))  # 20 days late
    assert [r["stage"] for r in late["sent"]] == ["overdue_14"]  # "due" and "overdue_7" were missed: skipped
    assert "20 days overdue" in mailbox[1]["subject"]
    assert ok(client.post(collections(setup, "/reminders/run?as_of=2026-11-25"), headers=dana))["sent"] == []

    detail = ok(client.get(f"{base(setup, 'ember')}/customer-invoices/{invoice['id']}", headers=dana))
    assert [r["stage"] for r in detail["reminders"]] == ["before_due", "overdue_14"]


def test_receivables_show_aging_and_the_next_reminder(client, setup, blue_door, mailbox):
    dana = as_person(setup, "dana", "ember")
    issued_invoice(client, setup, blue_door, invoice_date="2026-10-01", amount="110")   # due 31 Oct
    issued_invoice(client, setup, blue_door, invoice_date="2026-11-10", amount="40")    # due 10 Dec
    ok(client.post(collections(setup, "/reminders/run?as_of=2026-11-12"), headers=dana))

    view = ok(client.get(collections(setup, "?as_of=2026-11-12"), headers=dana))
    assert (view["total_outstanding"], view["overdue_outstanding"]) == ("150.00", "110.00")
    assert view["buckets"]["days_8_14"] == "110.00" and view["buckets"]["not_due"] == "40.00"
    late = next(i for i in view["invoices"] if i["days_overdue"] > 0)
    assert (late["days_overdue"], late["last_reminder_stage"], late["next_stage"], late["next_reminder_on"]) == \
        (12, "overdue_7", "overdue_14", "2026-11-14")


def test_payments_from_offline_customers_can_be_partial(client, setup, blue_door, mailbox):
    dana = as_person(setup, "dana", "ember")
    invoice = issued_invoice(client, setup, blue_door)
    pay = collections(setup, f"/invoices/{invoice['id']}/payments")

    assert ok(client.post(pay, json={"amount": "60.00"}, headers=dana))["status"] == "issued"
    [open_one] = ok(client.get(collections(setup, "?as_of=2026-11-12"), headers=dana))["invoices"]
    assert open_one["outstanding"] == "50.00"
    too_much = client.post(pay, json={"amount": "60.00"}, headers=dana)
    assert too_much.status_code == 409 and "50.00" in too_much.json()["detail"]
    assert ok(client.post(pay, json={"amount": "50.00"}, headers=dana))["status"] == "paid"
    assert ok(client.get(collections(setup), headers=dana))["invoices"] == []
    assert ok(client.post(collections(setup, "/reminders/run?as_of=2026-12-31"), headers=dana))["sent"] == []


def test_connected_customers_pay_through_supplysense_and_roles_are_checked(client, setup, connection):
    po = sent_po(client, setup, "ember_at_corner", [("Espresso blend", "10", "12.50")])
    issued = ember_invoices_po(client, setup, po)
    refused = client.post(collections(setup, f"/invoices/{issued['id']}/payments"), json={"amount": "1.00"},
                          headers=as_person(setup, "dana", "ember"))
    assert refused.status_code == 409 and "connected" in refused.json()["detail"]

    setup["vic"] = uuid.uuid4()
    connection.execute(text("INSERT INTO companies.users (id, email, display_name) VALUES (:id, :e, 'Vic')"),
                       {"id": setup["vic"], "e": f"vic-{setup['vic']}@test.example"})
    add_role(connection, setup["ember"], setup["vic"], "viewer")
    viewer = as_person(setup, "vic", "ember")
    assert client.get(collections(setup), headers=viewer).status_code == 200
    assert client.post(collections(setup, "/reminders/run"), headers=viewer).status_code == 403

    # A customer without a contact address: the reminder is recorded, not emailed.
    view = ok(client.post(collections(setup, "/reminders/run?as_of=2027-06-01"), headers=as_person(setup, "dana", "ember")))
    assert [(r["stage"], r["delivery"]) for r in view["sent"]] == [("overdue_30", "no_email")]
    set_tenant_context(connection, company_id=setup["corner"])
    assert connection.execute(text("SELECT count(*) FROM collections.reminders")).scalar_one() == 0  # Ember's only


def test_late_risk_comes_from_the_ml_service_and_is_optional(client, setup, blue_door, monkeypatch):
    from app.shared import ml_client

    dana = as_person(setup, "dana", "ember")
    invoice = issued_invoice(client, setup, blue_door)
    asked = {}

    def fake_predict(company_id, invoices, predict_for):
        asked.update(company_id=company_id, invoices=invoices, predict_for=predict_for)
        return {"model": {"trained_at": "2026-12-01T00:00:00+00:00", "trained_on": 140, "metrics": {"roc_auc": 0.89}},
                "predictions": {invoice["id"]: {"probability": 0.81, "reason": "Usually pays 12 days after the due date"}}}

    monkeypatch.setattr(ml_client, "predict_payment_delay", fake_predict)
    view = ok(client.get(collections(setup), headers=dana))
    [row] = view["invoices"]
    assert (row["late_risk"], row["late_risk_reason"]) == (0.81, "Usually pays 12 days after the due date")
    assert view["risk_model"]["metrics"]["roc_auc"] == 0.89
    assert asked["company_id"] == str(setup["ember"]) and asked["predict_for"] == [invoice["id"]]
    assert [i["id"] for i in asked["invoices"]] == [invoice["id"]]  # Ember's own invoices only

    monkeypatch.setattr(ml_client, "predict_payment_delay", lambda *args: None)  # service off
    [row] = ok(client.get(collections(setup), headers=dana))["invoices"]
    assert row["late_risk"] is None


def test_the_ml_client_gives_up_quietly(monkeypatch):
    from app.config import settings
    from app.shared import ml_client

    monkeypatch.setattr(settings, "ml_service_url", "http://127.0.0.1:9")  # nothing listens there
    assert ml_client.predict_payment_delay("c", [], ["x"]) is None
    monkeypatch.setattr(settings, "ml_service_url", "")
    assert ml_client.predict_payment_delay("c", [], ["x"]) is None
