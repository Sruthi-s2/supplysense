import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CustomerInvoiceDetail } from "@/components/sales/CustomerInvoiceDetail";
import { SalesOrderDetail } from "@/components/sales/SalesOrderDetail";
import { SalesOrdersPage } from "@/components/sales/SalesOrdersPage";

const INCOMING = {
  id: "so1", number: "SO-2026-0001", partner_id: "p1", customer_name: "Corner Cup Cafes", customer_reference: "PO-2026-0004",
  status: "new", currency: "USD", order_date: "2026-11-30", requested_date: "2026-12-20", total: "500.00", connected: true,
  channel: "supplysense", created_at: "2026-11-30T10:00:00Z",
};
const MANUAL = { ...INCOMING, id: "so2", number: "SO-2026-0002", customer_name: "Blue Door Cafe", customer_reference: null,
  status: "shipped", connected: false, channel: "manual", total: "110.00" };
const FROM_API = { ...INCOMING, id: "so3", number: "SO-2026-0003", customer_name: "Green Leaf Deli", customer_reference: "GL-77",
  connected: false, channel: "api", total: "90.00" };
const EMAIL_DRAFT = {
  id: "d1", kind: "sales_order", source: "email", filename: "order.pdf", sender: "orders@bluedoor.example", subject: "Order",
  status: "pending", model: null, error: null, created_at: "2026-12-01T09:00:00Z",
  draft: { partner_name: "Blue Door Cafe", reference: "BD-1001", requested_date: null, total: "248.00", lines: [], warnings: [] },
  result: null,
};

const ORDER = {
  ...INCOMING, notes: null, created_by: null, decided_by: null, decided_at: null, rejection_reason: null, shipped_at: null,
  cancelled_at: null, invoices: [],
  lines: [{ id: "l1", line_no: 1, description: "Ethiopia espresso blend", quantity: "40.000", unit: "kg",
            unit_price: "12.5000", amount: "500.00" }],
};

const INVOICE = {
  id: "inv1", number: "INV-2026-0001", sales_order_id: "so2", sales_order_number: "SO-2026-0002", partner_id: "p2",
  customer_name: "Blue Door Cafe", customer_reference: null, status: "draft", currency: "USD", invoice_date: "2026-11-30",
  due_date: "2026-12-30", total: "110.00", created_at: "2026-11-30T10:00:00Z", notes: null, created_by: "u1",
  issued_by: null, issued_at: null, cancelled_at: null, paid_at: null, paid_amount: null, credit_amount: "0.00", dispute: null, connected: false, reminders: [],
  lines: [{ id: "il1", line_no: 1, sales_order_line_id: "l9", description: "House blend", quantity: "10.000", unit: "kg",
            unit_price: "11.0000", amount: "110.00" }],
};

type Call = { method: string; path: string; body?: unknown };

function mockServer(roles: string[], order: object = ORDER) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "ember", name: "Ember Roasters", roles }, user: {} });
    if (path.endsWith("/sales-orders")) return json([INCOMING, MANUAL, FROM_API]);
    if (path.includes("/agents/intake")) return json({ items: [EMAIL_DRAFT], kinds: ["sales_order"], mailboxes: {}, email_on: true });
    if (path.endsWith("/accept")) return json({ ...order, status: "accepted" });
    if (path.endsWith("/reject")) return json({ ...order, status: "rejected", rejection_reason: "Out of stock" });
    if (path.endsWith("/issue")) return json({ ...INVOICE, status: "issued", issued_at: "2026-11-30T11:00:00Z" });
    if (path.includes("/sales-orders/")) return json(order);
    if (path.includes("/customer-invoices/")) return json(INVOICE);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/sales-orders" element={<SalesOrdersPage />} />
        <Route path="/c/:alias/sales-orders/:id" element={<SalesOrderDetail />} />
        <Route path="/c/:alias/customer-invoices/:id" element={<CustomerInvoiceDetail />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Sales orders list", () => {
  it("shows incoming and manual orders and filters by tab", async () => {
    mockServer(["sales"]);
    renderAt("/c/ember/sales-orders");
    const row = (await screen.findByText("SO-2026-0001")).closest("tr")!;
    expect(within(row).getByText("PO-2026-0004")).toBeInTheDocument();
    expect(within(row).getByLabelText("Connected customer")).toBeInTheDocument();
    expect(within(row).getByText("New")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: /To invoice/ }));
    expect(screen.getByText("SO-2026-0002")).toBeInTheDocument();
    expect(screen.queryByText("SO-2026-0001")).not.toBeInTheDocument();
  });

  it("offers Add manually only to sales, owners and admins", async () => {
    mockServer(["ar"]);
    renderAt("/c/ember/sales-orders");
    await screen.findByText("SO-2026-0001");
    expect(screen.queryByRole("button", { name: /Add manually/ })).not.toBeInTheDocument();
  });

  it("collects every order waiting for approval in one tab, with its source", async () => {
    mockServer(["sales"]);
    renderAt("/c/ember/sales-orders");
    await screen.findByText("SO-2026-0001");
    expect(screen.getByRole("button", { name: /Add manually/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "To approve (3)" }));  // SupplySense + partner API + email draft
    expect(within(screen.getByText("SO-2026-0001").closest("tr")!).getByText("SupplySense")).toBeInTheDocument();
    expect(within(screen.getByText("SO-2026-0003").closest("tr")!).getByText("Partner API")).toBeInTheDocument();
    const draft = screen.getByText("BD-1001").closest("tr")!;
    expect(within(draft).getByText("Email")).toBeInTheDocument();
    expect(within(draft).getByText("Check in Document inbox")).toBeInTheDocument();
    expect(screen.queryByText("SO-2026-0002")).not.toBeInTheDocument();  // shipped: not waiting
  });
});

describe("Sales order page", () => {
  it("lets sales accept an incoming order", async () => {
    const calls = mockServer(["sales"]);
    renderAt("/c/ember/sales-orders/so1");
    expect(await screen.findByText(/sent this as purchase order PO-2026-0004/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Accept/ }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/sales-orders/so1/accept"))).toBe(true);
    expect(await screen.findByRole("button", { name: /Mark as shipped/ })).toBeInTheDocument();
  });

  it("asks for a reason before rejecting", async () => {
    const calls = mockServer(["owner"]);
    renderAt("/c/ember/sales-orders/so1");
    await userEvent.click(await screen.findByRole("button", { name: /^Reject$/ }));
    const confirm = screen.getByRole("button", { name: "Reject order" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Reason"), "Out of stock");
    await userEvent.click(confirm);
    expect(calls.find((c) => c.path.endsWith("/reject"))?.body).toEqual({ reason: "Out of stock" });
  });

  it("shows no actions to a viewer", async () => {
    mockServer(["viewer"]);
    renderAt("/c/ember/sales-orders/so1");
    await screen.findByText("Ethiopia espresso blend");
    expect(screen.queryByRole("button", { name: /Accept/ })).not.toBeInTheDocument();
  });
});

describe("Customer invoice page", () => {
  it("lets AR issue a draft", async () => {
    const calls = mockServer(["ar"]);
    renderAt("/c/ember/customer-invoices/inv1");
    await userEvent.click(await screen.findByRole("button", { name: /Issue invoice/ }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/customer-invoices/inv1/issue"))).toBe(true);
    expect(await screen.findByText("Issued")).toBeInTheDocument();
  });
});
