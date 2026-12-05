"""The Document inbox: orders and bills by email or upload become drafts; a person approves before anything is made."""

import base64
import io

import httpx2
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from openpyxl import Workbook

from app.intake import mailbox_kind, new_mail
from app.main import create_app
from app.store import Store
from tests.conftest import OTHER_TOKEN, SETTINGS, TOKEN
from tests.test_documents import INVOICE_PDF, READ, pdf_with_text

OWNER = {"Authorization": f"Bearer {TOKEN}"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def excel(rows: list[list]) -> bytes:
    book = Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def upload(client, kind: str, data: bytes, content_type: str, token=TOKEN):
    return client.post("/intake/upload", headers={"Authorization": f"Bearer {token}"}, json={
        "company": "ember", "kind": kind, "filename": "file", "content_type": content_type,
        "data_base64": base64.b64encode(data).decode()})


def items(client, token=TOKEN):
    return client.get("/intake?company=ember", headers={"Authorization": f"Bearer {token}"}).json()["items"]


def test_excel_list_becomes_one_pending_draft_per_order_and_nothing_is_created(client, core):
    data = excel([["Supplier", "Reference", "SKU", "Description", "Qty", "Price"],
                  ["Bean Barn", "R-1", "ESP-1", "Espresso beans", 10, 17.5],
                  ["Bean Barn", "R-1", "", "Mug", 4, None],
                  ["Bean Brothers", "R-2", "", "Espresso beans 1kg", 3, 18]])
    assert upload(client, "purchase_order", data, XLSX).json() == {"added": 2}
    drafts = {i["draft"]["reference"]: i for i in items(client)}
    first = drafts["R-1"]
    assert first["status"] == "pending" and first["draft"]["partner_id"] == "s-2"
    assert [(l["product_id"], l["quantity"], l["unit_price"]) for l in first["draft"]["lines"]] == [
        ("p-1", "10", "17.5"), ("p-2", "4", "4.00")]  # no price on the sheet: the catalogue price
    assert not core.posts()  # read and matched only


def test_approving_creates_it_with_the_persons_token_once(client, core):
    upload(client, "purchase_order", excel([["Supplier", "Description", "Quantity", "Unit price"],
                                            ["Bean Barn", "Espresso beans 1kg", 5, 18]]), XLSX)
    item = items(client)[0]
    done = client.post(f"/intake/{item['id']}/approve?company=ember", headers=OWNER).json()
    assert done["status"] == "approved" and done["result"]["number"] == "NEW-1"
    path, body, auth = core.posts()[0]
    assert path == "/purchase-orders" and body["partner_id"] == "s-2" and auth == f"Bearer {TOKEN}"
    assert client.post(f"/intake/{item['id']}/approve?company=ember", headers=OWNER).status_code == 409
    assert len(core.posts()) == 1


def test_unknown_partner_cannot_be_approved_and_reject_works(client, core):
    upload(client, "sales_order", excel([["Customer", "Description", "Qty", "Price"], ["Nobody Inc", "Mug", 1, 4]]), XLSX)
    item = items(client)[0]
    assert any("Partners" in w for w in item["draft"]["warnings"])
    assert client.post(f"/intake/{item['id']}/approve?company=ember", headers=OWNER).status_code == 422
    assert client.post(f"/intake/{item['id']}/reject?company=ember", headers=OWNER).json()["status"] == "rejected"
    assert not core.posts()


def test_supplier_invoice_pdf_is_read_and_approved_into_a_supplier_invoice(client, model, core):
    model.use("record_invoice", **READ)
    assert upload(client, "supplier_invoice", INVOICE_PDF, "application/pdf").json() == {"added": 1}
    item = items(client)[0]
    client.post(f"/intake/{item['id']}/approve?company=ember", headers=OWNER)
    path, body, _ = core.posts()[0]
    assert path == "/supplier-invoices" and body["purchase_order_id"] == "po-7"
    assert body["supplier_invoice_number"] == "BB-1042" and len(body["lines"]) == 2
    assert body["channel"] == "email"  # Supplier invoices shows where it came from


def test_customer_po_pdf_is_read_by_the_local_model(client, model):
    model.use("record_order", partner_name="Bean Brothers", reference="HN-55",
              lines=[{"description": "Espresso beans 1kg", "quantity": 6, "unit_price": 19}])
    upload(client, "sales_order", pdf_with_text(["Bean Brothers PO HN-55", "Espresso beans 1kg 6 x 19"]),
           "application/pdf")
    draft = items(client)[0]["draft"]
    assert draft["reference"] == "HN-55" and draft["lines"][0]["product_id"] == "p-1"


def test_roles_decide_what_a_person_may_upload_and_see(client, core):
    core.other_roles = ["ar"]  # AR handles none of the three
    assert upload(client, "sales_order", b"x", XLSX, token=OTHER_TOKEN).status_code == 403
    core.other_roles = ["ap"]
    assert upload(client, "sales_order", b"x", XLSX, token=OTHER_TOKEN).status_code == 403


def test_mail_is_read_from_the_company_mailboxes_once():
    assert mailbox_kind("orders@ember.supplysense.test", "ember", "supplysense.test") == "sales_order"
    assert mailbox_kind("Invoices@Ember.supplysense.test", "ember", "supplysense.test") == "supplier_invoice"
    assert mailbox_kind("orders@other.supplysense.test", "ember", "supplysense.test") is None

    def mailpit(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/v1/messages":
            return httpx2.Response(200, json={"messages": [
                {"ID": "m1", "To": [{"Address": "orders@ember.supplysense.test"}], "From": {"Address": "a@b.c"},
                 "Subject": "PO", "Attachments": 1},
                {"ID": "m2", "To": [{"Address": "someone@else.test"}], "Attachments": 1}]})
        if request.url.path == "/api/v1/message/m1":
            return httpx2.Response(200, json={"Attachments": [
                {"PartID": "2", "FileName": "po.pdf", "ContentType": "application/pdf"}]})
        return httpx2.Response(200, content=b"%PDF")

    http = httpx2.Client(transport=httpx2.MockTransport(mailpit))
    found = new_mail(http, "http://mailpit:8025", "ember", "supplysense.test", lambda mail_id: False)
    assert [(m["mail_id"], m["kind"], m["filename"]) for m in found] == [("m1/2", "sales_order", "po.pdf")]
    assert new_mail(http, "http://mailpit:8025", "ember", "supplysense.test", lambda mail_id: True) == []
