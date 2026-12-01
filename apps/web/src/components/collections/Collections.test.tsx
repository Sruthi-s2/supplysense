import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CollectionsPage } from "@/components/collections/CollectionsPage";
import { CustomerInvoiceDetail } from "@/components/sales/CustomerInvoiceDetail";

const LATE = {
  invoice_id: "i1", number: "INV-2026-0004", partner_id: "p1", customer_name: "Blue Door Cafe", customer_reference: "Phone order",
  connected: false, currency: "USD", invoice_date: "2026-10-01", due_date: "2026-10-31", total: "228.00", credit_amount: "0.00",
  paid_amount: "0.00", outstanding: "228.00", days_overdue: 20, bucket: "days_15_30", last_reminder_stage: "overdue_14",
  last_reminder_at: "2026-11-20T09:00:00Z", next_stage: "overdue_30", next_reminder_on: "2026-11-30",
  late_risk: 0.82, late_risk_reason: "Usually pays 12 days after the due date",
};
const RECEIVABLES = {
  as_of: "2026-11-20", total_outstanding: "338.00", overdue_outstanding: "228.00",
  buckets: { not_due: "110.00", days_1_7: "0.00", days_8_14: "0.00", days_15_30: "228.00", days_over_30: "0.00" },
  invoices: [LATE],
  risk_model: { trained_at: "2026-12-01T00:00:00+00:00", trained_on: 141, metrics: { roc_auc: 0.89 } },
};
const INVOICE = {
  id: "i1", number: "INV-2026-0004", sales_order_id: "so1", sales_order_number: "SO-2026-0004", partner_id: "p1",
  customer_name: "Blue Door Cafe", customer_reference: "Phone order", status: "issued", currency: "USD",
  invoice_date: "2026-10-01", due_date: "2026-10-31", total: "228.00", created_at: "2026-10-01T10:00:00Z", notes: null,
  created_by: "u1", issued_by: "u1", issued_at: "2026-10-01T10:00:00Z", cancelled_at: null, paid_at: null, paid_amount: null,
  credit_amount: "0.00", dispute: null, connected: false,
  reminders: [{ id: "r1", stage: "overdue_14", days_from_due: 20, amount_due: "228.00", delivery: "email",
                sent_to: "accounts@bluedoor.example", subject: "Invoice INV-2026-0004 is 20 days overdue",
                created_at: "2026-11-20T09:00:00Z" }],
  lines: [],
};

type Call = { method: string; path: string; body?: unknown };

function mockServer(roles: string[]) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "ember", name: "Ember Roasters", roles }, user: {} });
    if (path.endsWith("/collections")) return json(RECEIVABLES);
    if (path.endsWith("/reminders/run")) return json({ as_of: "2026-11-20", sent: [{ ...INVOICE.reminders[0], invoice_number: "INV-2026-0004", customer_name: "Blue Door Cafe" }] });
    if (path.endsWith("/payments")) return json({ invoice_id: "i1", status: "issued" });
    if (path.includes("/customer-invoices/")) return json(INVOICE);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/collections" element={<CollectionsPage />} />
        <Route path="/c/:alias/customer-invoices/:id" element={<CustomerInvoiceDetail />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Collections", () => {
  it("shows what is owed, how late, and the next reminder", async () => {
    mockServer(["ar"]);
    renderAt("/c/ember/collections");
    const row = (await screen.findByText("INV-2026-0004")).closest("tr")!;
    expect(within(row).getByText("20 days")).toBeInTheDocument();
    expect(within(row).getByText(/14 days overdue/)).toBeInTheDocument();
    expect(within(row).getByText(/30 days overdue/)).toBeInTheDocument();
    expect(screen.getByText("$338.00")).toBeInTheDocument();
  });

  it("shows the predicted late risk with its reason", async () => {
    mockServer(["ar"]);
    renderAt("/c/ember/collections");
    const row = (await screen.findByText("INV-2026-0004")).closest("tr")!;
    expect(within(row).getByText("High · 82%")).toBeInTheDocument();
    expect(within(row).getByText("Usually pays 12 days after the due date")).toBeInTheDocument();
    expect(screen.getByText(/own customers' payment history/)).toBeInTheDocument();
  });

  it("lets AR send the due reminders", async () => {
    const calls = mockServer(["ar"]);
    renderAt("/c/ember/collections");
    await userEvent.click(await screen.findByRole("button", { name: /Send due reminders/ }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/collections/reminders/run"))).toBe(true);
    await vi.waitFor(() =>  // the list is reloaded to show the new "last reminder"
      expect(calls.filter((c) => c.method === "GET" && c.path.endsWith("/collections"))).toHaveLength(2));
  });

  it("hides the button from people without an AR role", async () => {
    mockServer(["sales"]);
    renderAt("/c/ember/collections");
    await screen.findByText("INV-2026-0004");
    expect(screen.queryByRole("button", { name: /Send due reminders/ })).not.toBeInTheDocument();
  });
});

describe("Customer invoice", () => {
  it("lists reminders and records a part-payment from an offline customer", async () => {
    const calls = mockServer(["ar"]);
    renderAt("/c/ember/customer-invoices/i1");
    expect(await screen.findByText(/emailed to accounts@bluedoor.example/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Record payment/ }));
    const amount = screen.getByLabelText("Amount received");
    expect(amount).toHaveValue(228);
    await userEvent.clear(amount);
    await userEvent.type(amount, "100");
    await userEvent.click(screen.getAllByRole("button", { name: "Record payment" }).at(-1)!);
    expect(calls.find((c) => c.path.endsWith("/payments"))?.body).toEqual({ amount: "100.00" });
  });
});
