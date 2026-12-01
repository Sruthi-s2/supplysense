"""Catalogue through the real app (rolled back): products, product lines on orders, and stock."""

import pytest

from tests.db.test_payables_api import (  # noqa: F401  (client and setup are fixtures)
    as_person,
    base,
    client,
    ok,
    receive,
    setup,
)

pytestmark = pytest.mark.db


def product(client, demo, company, person, sku, name, price, **extra):
    body = {"sku": sku, "name": name, "unit": "bag", "unit_price": price, "currency": "USD", **extra}
    return client.post(f"{base(demo, company)}/products", json=body, headers=as_person(demo, person, company))


def test_products_are_listed_searched_and_kept_per_company(client, setup):
    priya = as_person(setup, "priya", "ember")
    ok(product(client, setup, "ember", "priya", "EB-1", "House espresso blend", "18.00", reorder_level="5"), 201)
    ok(product(client, setup, "ember", "dana", "EB-2", "Decaf Colombia", "19.50"), 201)  # Dana is sales at Ember

    duplicate = product(client, setup, "ember", "priya", "EB-1", "Again", "1")
    assert duplicate.status_code == 409 and "EB-1" in duplicate.json()["detail"]
    assert [p["sku"] for p in ok(client.get(f"{base(setup, 'ember')}/products?q=decaf", headers=priya))] == ["EB-2"]
    assert ok(client.get(f"{base(setup, 'corner')}/products", headers=as_person(setup, "maya", "corner"))) == []

    [first] = [p for p in ok(client.get(f"{base(setup, 'ember')}/products", headers=priya)) if p["sku"] == "EB-1"]
    assert first["low_stock"] is True  # 0 on hand, reorder at 5
    counted = ok(client.post(f"{base(setup, 'ember')}/products/{first['id']}/stock-count", json={"on_hand": "40"},
                             headers=priya))
    assert (counted["stock_on_hand"], counted["low_stock"]) == ("40.000", False)
    hidden = ok(client.patch(f"{base(setup, 'ember')}/products/{first['id']}", json={"active": False}, headers=priya))
    assert hidden["active"] is False
    assert [p["sku"] for p in ok(client.get(f"{base(setup, 'ember')}/products", headers=priya))] == ["EB-2"]


def test_only_buyers_sales_owners_and_admins_change_the_catalogue(client, setup):
    refused = product(client, setup, "corner", "dana", "X-1", "Milk", "1.10")  # Dana is AP at Corner Cup
    assert refused.status_code == 403


def test_a_catalogue_line_reaches_the_suppliers_product_and_moves_stock(client, setup):
    seller = ok(product(client, setup, "ember", "priya", "EB-1", "House espresso blend", "18.00"), 201)
    ok(client.post(f"{base(setup, 'ember')}/products/{seller['id']}/stock-count", json={"on_hand": "100"},
                   headers=as_person(setup, "priya", "ember")))
    bought = ok(product(client, setup, "corner", "maya", "EB-1", "Ember house espresso", "18.00"), 201)  # Maya buys

    maya = as_person(setup, "maya", "corner")
    body = {"partner_id": str(setup["ember_at_corner"]),
            "lines": [{"product_id": bought["id"], "description": "Ember house espresso", "quantity": "30",
                       "unit": "bag", "unit_price": "18.00"}]}
    po = ok(client.post(f"{base(setup, 'corner')}/purchase-orders", json=body, headers=maya), 201)
    assert po["lines"][0]["product_id"] == bought["id"]
    ok(client.post(f"{base(setup, 'corner')}/purchase-orders/{po['id']}/submit", headers=as_person(setup, "priya", "corner")))
    sent = ok(client.post(f"{base(setup, 'corner')}/purchase-orders/{po['id']}/send", headers=maya))

    dana = as_person(setup, "dana", "ember")
    [order] = ok(client.get(f"{base(setup, 'ember')}/sales-orders", headers=dana))
    so = f"{base(setup, 'ember')}/sales-orders/{order['id']}"
    assert ok(client.get(so, headers=dana))["lines"][0]["product_id"] == seller["id"]  # matched by SKU
    ok(client.post(f"{so}/accept", headers=dana))
    ok(client.post(f"{so}/ship", headers=dana))
    assert ok(client.get(f"{base(setup, 'ember')}/products/{seller['id']}", headers=dana))["stock_on_hand"] == "70.000"

    receive(client, setup, sent, "28")
    assert ok(client.get(f"{base(setup, 'corner')}/products/{bought['id']}", headers=maya))["stock_on_hand"] == "28.000"


def test_inactive_or_unknown_products_cannot_go_on_an_order(client, setup):
    maya = as_person(setup, "maya", "corner")
    bought = ok(product(client, setup, "corner", "maya", "M-1", "Milk", "1.10"), 201)
    ok(client.patch(f"{base(setup, 'corner')}/products/{bought['id']}", json={"active": False}, headers=maya))
    body = {"partner_id": str(setup["dairy"]),
            "lines": [{"product_id": bought["id"], "description": "Milk", "quantity": "1", "unit": "l", "unit_price": "1"}]}
    refused = client.post(f"{base(setup, 'corner')}/purchase-orders", json=body, headers=maya)
    assert refused.status_code == 422 and "catalogue" in refused.json()["detail"]
