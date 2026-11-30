"""Recording deliveries (goods receipts) against purchase orders, through the real app and database (rolled back)."""

import pytest

from tests.db.test_purchase_orders_api import LARGE, as_person, client, draft, leo, supplier, url  # noqa: F401

pytestmark = pytest.mark.db


@pytest.fixture
def sent_po(client, demo, supplier):
    """A sent PO from Priya: 100 kg Colombia + 60 kg Brazil."""
    priya = as_person(demo, "priya", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=priya).json()
    client.post(url(demo, f"/{po['id']}/submit"), headers=priya)
    return client.post(url(demo, f"/{po['id']}/send"), headers=priya).json()


def receive(client, demo, po, *quantities, person="priya", **extra):
    lines = [{"purchase_order_line_id": line["id"], "quantity": q}
             for line, q in zip(po["lines"], quantities) if q is not None]
    return client.post(url(demo, f"/{po['id']}/receipts"), json={"lines": lines, **extra},
                       headers=as_person(demo, person, "ember"))


def test_part_delivery_then_the_rest(client, demo, sent_po):
    first = receive(client, demo, sent_po, "60", None, received_date="2026-12-10", notes="Brazil comes next week")
    assert first.status_code == 201, first.text
    po = first.json()
    assert po["status"] == "partially_received"
    assert [line["received_quantity"] for line in po["lines"]] == ["60.000", "0.000"]
    assert po["receipts"][0]["number"].startswith("GR-") and po["receipts"][0]["received_date"] == "2026-12-10"

    po = receive(client, demo, po, "40", "60").json()
    assert po["status"] == "received" and len(po["receipts"]) == 2
    assert [line["received_quantity"] for line in po["lines"]] == ["100.000", "60.000"]


def test_cannot_receive_more_than_was_ordered(client, demo, sent_po):
    receive(client, demo, sent_po, "98", None)
    too_many = receive(client, demo, sent_po, "5", None)
    assert too_many.status_code == 422 and "only 2 kg still to come" in too_many.json()["detail"]


def test_only_sent_orders_can_be_received(client, demo, leo, supplier):
    leo_h = as_person(demo, "leo", "ember")
    po = client.post(url(demo), json=draft(supplier, *LARGE), headers=leo_h).json()
    assert receive(client, demo, po, "1", None, person="leo").status_code == 409   # still a draft


def test_line_from_another_order_is_refused(client, demo, sent_po, supplier):
    priya = as_person(demo, "priya", "ember")
    other = client.post(url(demo), json=draft(supplier, *LARGE), headers=priya).json()
    body = {"lines": [{"purchase_order_line_id": other["lines"][0]["id"], "quantity": "1"}]}
    response = client.post(url(demo, f"/{sent_po['id']}/receipts"), json=body, headers=priya)
    assert response.status_code == 422


def test_received_goods_block_cancelling(client, demo, sent_po):
    receive(client, demo, sent_po, "10", None)
    cancel = client.post(url(demo, f"/{sent_po['id']}/cancel"), headers=as_person(demo, "priya", "ember"))
    assert cancel.status_code == 409


def test_viewers_cannot_record_deliveries(client, demo, sent_po):
    dana = as_person(demo, "dana", "ember", "corner")
    lines = [{"purchase_order_line_id": sent_po["lines"][0]["id"], "quantity": "1"}]
    assert client.post(url(demo, f"/{sent_po['id']}/receipts"), json={"lines": lines}, headers=dana).status_code == 403
