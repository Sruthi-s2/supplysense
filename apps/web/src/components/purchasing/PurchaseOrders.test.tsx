import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PurchaseOrderDetail } from "@/components/purchasing/PurchaseOrderDetail";
import { PurchaseOrdersPage } from "@/components/purchasing/PurchaseOrdersPage";

const SUMMARY = {
  id: "po1", number: "PO-2026-0001", partner_id: "p3", supplier_name: "Highland Coffee Growers", status: "sent",
  currency: "USD", order_date: "2026-11-30", expected_date: "2026-12-15", total: "1209.00", created_at: "2026-11-30T10:00:00Z",
};
const DRAFT = { ...SUMMARY, id: "po2", number: "PO-2026-0002", status: "draft", total: "190.00", supplier_name: "Bean Co" };

const ORDER = {
  ...SUMMARY, notes: "Deliver to the roastery", created_by: "u1", approved_by: "u1", approved_at: "2026-11-30T10:05:00Z",
  sent_at: "2026-11-30T10:06:00Z", cancelled_at: null, approval_limit: "1000",
  lines: [
    { id: "l1", line_no: 1, description: "Colombia Huila green beans", quantity: "100.000", unit: "kg",
      unit_price: "8.2500", amount: "825.00", received_quantity: "60.000" },
    { id: "l2", line_no: 2, description: "Brazil Santos green beans", quantity: "60.000", unit: "kg",
      unit_price: "6.4000", amount: "384.00", received_quantity: "0.000" },
  ],
  receipts: [],
};

type Call = { method: string; path: string; body?: unknown };

function mockServer(roles: string[], order: object = ORDER) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "ember", name: "Ember Roasters", roles }, user: {} });
    if (path.endsWith("/purchase-orders")) return json([SUMMARY, DRAFT]);
    if (path.endsWith("/receipts")) return json({ ...order, status: "received" });
    if (path.endsWith("/approve")) return json({ ...order, status: "approved" });
    if (path.includes("/purchase-orders/")) return json(order);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/purchase-orders" element={<PurchaseOrdersPage />} />
        <Route path="/c/:alias/purchase-orders/:id" element={<PurchaseOrderDetail />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Purchase orders list", () => {
  it("shows orders with status and total, and filters by tab", async () => {
    mockServer(["buyer"]);
    renderAt("/c/ember/purchase-orders");
    const row = (await screen.findByText("PO-2026-0001")).closest("tr")!;
    expect(within(row).getByText("Sent")).toBeInTheDocument();
    expect(within(row).getByText("$1,209.00")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: /Drafts/ }));
    expect(screen.getByText("PO-2026-0002")).toBeInTheDocument();
    expect(screen.queryByText("PO-2026-0001")).not.toBeInTheDocument();
  });

  it("offers New purchase order only to buyers, owners and admins", async () => {
    mockServer(["ar"]);
    renderAt("/c/ember/purchase-orders");
    await screen.findByText("PO-2026-0001");
    expect(screen.queryByRole("button", { name: /New purchase order/ })).not.toBeInTheDocument();
  });
});

describe("Purchase order page", () => {
  it("shows lines with what has been received", async () => {
    mockServer(["buyer"]);
    renderAt("/c/ember/purchase-orders/po1");
    const row = (await screen.findByText("Colombia Huila green beans")).closest("tr")!;
    expect(within(row).getByText("100 kg")).toBeInTheDocument();
    expect(within(row).getByText("60 kg")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Record delivery/ })).toBeInTheDocument();
  });

  it("records a delivery with what is still to come", async () => {
    const calls = mockServer(["buyer"]);
    renderAt("/c/ember/purchase-orders/po1");
    await userEvent.click(await screen.findByRole("button", { name: /Record delivery/ }));

    const colombia = screen.getByLabelText("Arrived now: Colombia Huila green beans");
    expect(colombia).toHaveValue(40); // 100 ordered - 60 already received
    await userEvent.clear(screen.getByLabelText("Arrived now: Brazil Santos green beans"));
    await userEvent.type(screen.getByLabelText("Arrived now: Brazil Santos green beans"), "55");
    await userEvent.click(screen.getByRole("button", { name: "Record delivery" }));

    const post = calls.find((c) => c.method === "POST" && c.path.endsWith("/receipts"))!;
    expect(post.body).toMatchObject({
      lines: [{ purchase_order_line_id: "l1", quantity: "40" }, { purchase_order_line_id: "l2", quantity: "55" }],
    });
  });

  it("lets an owner approve an order waiting for approval, but not a buyer", async () => {
    const waiting = { ...ORDER, status: "pending_approval", approved_by: null, approved_at: null, sent_at: null };
    mockServer(["buyer"], waiting);
    const { unmount } = renderAt("/c/ember/purchase-orders/po1");
    await screen.findByText(/above the \$1,000.00 approval/);
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
    unmount();

    const calls = mockServer(["owner"], waiting);
    renderAt("/c/ember/purchase-orders/po1");
    await userEvent.click(await screen.findByRole("button", { name: /Approve/ }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/po1/approve"))).toBe(true);
    expect(await screen.findByText("Approved", { selector: "span *, span" })).toBeInTheDocument();
  });
});
