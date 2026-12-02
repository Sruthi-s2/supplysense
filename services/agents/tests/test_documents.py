"""The Document agent: read an invoice file, clean it, match it to a purchase order."""

import base64

from app.documents import clean
from tests.conftest import OTHER_TOKEN, TOKEN

OWNER = {"Authorization": f"Bearer {TOKEN}"}


def pdf_with_text(lines: list[str]) -> bytes:
    """A minimal one-page PDF with the given lines of text (enough for text extraction)."""
    text = "BT /F1 11 Tf 50 750 Td " + " ".join(f"({l}) Tj 0 -16 Td" for l in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


INVOICE_PDF = pdf_with_text(["Bean Barn Ltd - INVOICE BB-1042", "Your order PO-00007", "Date 2026-11-28",
                             "Espresso beans 1kg  8 x 18.00", "Paper cups 12oz  4 x 31.50", "Total 270.00"])
READ = {"supplier_name": "Bean Barn Ltd", "supplier_invoice_number": "BB-1042", "invoice_date": "2026-11-28",
        "purchase_order_number": "PO-00007", "currency": "EUR", "total": 270,
        "lines": [{"description": "Espresso beans 1kg", "quantity": 8, "unit_price": 18},
                  {"description": "Paper cups 12oz", "quantity": 4, "unit_price": 31.5}]}


def upload(client, data: bytes, content_type="application/pdf", token=TOKEN):
    return client.post("/documents/read", headers={"Authorization": f"Bearer {token}"}, json={
        "company": "ember", "filename": "invoice.pdf", "content_type": content_type,
        "data_base64": base64.b64encode(data).decode()})


def test_local_model_reads_the_pdf_text_and_matches_the_po(client, model, core):
    model.use("record_invoice", **READ)
    body = upload(client, INVOICE_PDF).json()
    assert "BB-1042" in model.calls[0]["messages"][-1].content  # the PDF's text went to the local model
    assert body["model"] == "Local model (Qwen)"
    assert body["read"]["supplier_invoice_number"] == "BB-1042" and body["read"]["invoice_date"] == "2026-11-28"
    assert body["purchase_order_id"] == "po-7" and body["purchase_order_number"] == "PO-00007"
    assert [(l["purchase_order_line_id"], l["quantity"], l["unit_price"]) for l in body["lines"]] == [
        ("pl-1", "8", "18"), ("pl-2", "4", "31.5")]
    assert body["unmatched"] == [] and body["warnings"] == []
    assert all(r.method == "GET" for r in core.requests)  # nothing is saved


def test_cloud_reader_gets_the_file_itself_and_photos_work(core, model, cloud):
    import httpx2
    from fastapi.testclient import TestClient
    from langgraph.checkpoint.memory import InMemorySaver

    from app.main import create_app
    from app.store import Store
    from tests.conftest import SETTINGS

    seen = []

    def reader(data, kind):
        seen.append((len(data), kind))
        return {**READ, "uncertain_fields": ["invoice_date"]}

    core.ai["use_cloud"] = True
    client = TestClient(create_app(SETTINGS, httpx2.Client(transport=httpx2.MockTransport(core.handle)),
                                   store=Store("sqlite://"), checkpointer=InMemorySaver(), local=lambda: model,
                                   cloud=lambda: cloud, document_reader=reader))
    body = upload(client, b"\x89PNG fake image", "image/png").json()
    assert seen == [(15, "image/png")] and body["model"] == "Amazon Bedrock"
    assert body["warnings"][0] == "The agent was unsure about: invoice_date."

    def broken(data, kind):
        from app.models import ModelUnavailable
        raise ModelUnavailable("down")

    model.use("record_invoice", **READ)
    fallback = TestClient(create_app(SETTINGS, httpx2.Client(transport=httpx2.MockTransport(core.handle)),
                                     store=Store("sqlite://"), checkpointer=InMemorySaver(), local=lambda: model,
                                     cloud=lambda: cloud, document_reader=broken))
    assert upload(fallback, INVOICE_PDF).json()["model"] == "Local model (Qwen)"  # cloud failed: local reads it


def test_files_the_local_model_cannot_read(client, model):
    photo = upload(client, b"\x89PNG", "image/png")
    assert photo.status_code == 422 and "cloud model" in photo.json()["detail"]
    scan = upload(client, pdf_with_text([]))
    assert scan.status_code == 422 and "scan" in scan.json()["detail"]
    assert upload(client, b"x", "text/plain").status_code == 422
    assert model.calls == []


def test_only_ap_owners_and_admins(client, model, core):
    core.other_roles = ["sales"]
    assert upload(client, INVOICE_PDF, token=OTHER_TOKEN).status_code == 403


def test_unknown_po_and_extra_lines_become_warnings(client, model):
    model.use("record_invoice", supplier_name="Nobody Ltd", lines=[{"description": "x", "quantity": 1,
                                                                    "unit_price": 1}])
    body = upload(client, INVOICE_PDF).json()
    assert body["purchase_order_id"] is None and body["unmatched"] == ["x"]
    assert "choose it yourself" in body["warnings"][0]


def test_cleaning_flags_what_does_not_add_up():
    draft = clean({"invoice_date": "28/11/2026", "total": 999, "lines": [
        {"description": "Beans", "quantity": "2", "unit_price": "10"},
        {"description": "", "quantity": 1, "unit_price": 1}]})
    assert "invoice_date" not in draft and draft["uncertain_fields"] == ["invoice_date", "lines", "total"]
    assert len(draft["lines"]) == 1
