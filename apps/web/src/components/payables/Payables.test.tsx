import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SupplierInvoiceDetail } from "@/components/payables/SupplierInvoiceDetail";
import { SupplierInvoicesPage } from "@/components/payables/SupplierInvoicesPage";

const EXCEPTION = {
  id: "si1", number: "SI-2026-0001", supplier_invoice_number: "INV-2026-0003", partner_id: "p1", supplier_name: "Ember Roasters",
  purchase_order_id: "po1", purchase_order_number: "PO-2026-0004", status: "exception", currency: "USD",
  invoice_date: "2026-11-20", due_date: "2026-12-04", invoice_total: "500.00", payable_total: "475.00", credited_amount: "0.00", amount_to_pay: "475.00", connected: true,
  channel: "supplysense", created_at: "2026-11-20T10:00:00Z",
};
const PAID = { ...EXCEPTION, id: "si2", number: "SI-2026-0002", supplier_name: "Dairy Fresh Co", status: "paid", connected: false, channel: "api",
  invoice_total: "200.00", payable_total: "200.00", amount_to_pay: "200.00" };

const INVOICE = {
  ...EXCEPTION, notes: null, matched_at: "2026-11-20T10:00:00Z", created_by: null, approved_by: null, approved_at: null,
  paid_by: null, paid_at: null, paid_amount: null, rejection_reason: null, price_tolerance_percent: "2",
  payment_approval_limit: "1000", dispute: null,
  lines: [{ id: "l1", line_no: 1, purchase_order_line_id: "pl1", description: "Espresso blend", quantity: "40.000", unit: "kg",
            unit_price: "12.5000", amount: "500.00", po_unit_price: "12.5000", matched_quantity: "38.000", payable_amount: "475.00",
            match_status: "not_received", match_note: "Billed 40 kg, but only 38 received and not yet billed" }],
};

type Call = { method: string; path: string; body?: unknown };

function mockServer(roles: string[]) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "corner", name: "Corner Cup Cafes", roles }, user: {} });
    if (path.endsWith("/supplier-invoices")) return json([EXCEPTION, PAID]);
    if (path.endsWith("/approve")) return json({ ...INVOICE, status: "approved" });
    if (path.endsWith("/disputes")) return json({ id: "d1", number: "DSP-2026-0001" }, 201);
    if (path.includes("/supplier-invoices/")) return json(INVOICE);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/supplier-invoices" element={<SupplierInvoicesPage />} />
        <Route path="/c/:alias/matching" element={<SupplierInvoicesPage mode="matching" />} />
        <Route path="/c/:alias/supplier-invoices/:id" element={<SupplierInvoiceDetail />} />
        <Route path="/c/:alias/disputes/:id" element={<p>Dispute page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Supplier invoices", () => {
  it("lists billed and payable amounts", async () => {
    mockServer(["ap"]);
    renderAt("/c/corner/supplier-invoices");
    const row = (await screen.findByText("SI-2026-0001")).closest("tr")!;
    expect(within(row).getByText("$500.00")).toBeInTheDocument();
    expect(within(row).getByText("$475.00")).toBeInTheDocument();
    expect(within(row).getByText("Exception")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Enter invoice/ })).toBeInTheDocument();
  });

  it("shows where each bill came from", async () => {
    mockServer(["ap"]);
    renderAt("/c/corner/supplier-invoices");
    expect(within((await screen.findByText("SI-2026-0001")).closest("tr")!).getByText("SupplySense")).toBeInTheDocument();
    expect(within(screen.getByText("SI-2026-0002").closest("tr")!).getByText("Partner API")).toBeInTheDocument();
  });

  it("Matching opens on the exceptions", async () => {
    mockServer(["ap"]);
    renderAt("/c/corner/matching");
    expect(await screen.findByRole("heading", { name: "Matching" })).toBeInTheDocument();
    expect(await screen.findByText("SI-2026-0001")).toBeInTheDocument();
    expect(screen.queryByText("SI-2026-0002")).not.toBeInTheDocument();
  });
});

describe("Supplier invoice page", () => {
  it("explains each line's match and approves the payable amount", async () => {
    const calls = mockServer(["ap"]);
    renderAt("/c/corner/supplier-invoices/si1");
    expect(await screen.findByText(/only 38 received/)).toBeInTheDocument();
    expect(screen.getByText("Not received")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Approve \$475.00/ }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/supplier-invoices/si1/approve"))).toBe(true);
    expect(await screen.findByRole("button", { name: /Record payment/ })).toBeInTheDocument();
  });

  it("offers a dispute on a connected supplier's exception, suggesting the unpaid part", async () => {
    const calls = mockServer(["ap"]);
    renderAt("/c/corner/supplier-invoices/si1");
    await userEvent.click(await screen.findByRole("button", { name: /Raise dispute/ }));
    expect(screen.getByLabelText("Amount claimed")).toHaveValue(25);
    await userEvent.type(screen.getByLabelText("What went wrong"), "2 kg missing");
    await userEvent.click(screen.getByRole("button", { name: "Raise dispute" }));
    expect(await screen.findByText("Dispute page")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path.endsWith("/disputes"))?.body).toEqual({
      supplier_invoice_id: "si1", reason: "short_delivery", description: "2 kg missing", claimed_amount: "25.00",
    });
  });

  it("shows no actions without an AP role", async () => {
    mockServer(["buyer"]);
    renderAt("/c/corner/supplier-invoices/si1");
    await screen.findByText(/only 38 received/);
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });
});
