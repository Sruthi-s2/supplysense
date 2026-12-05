import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";

const CUSTOMER = { company: "Ember Roasters", partner: "Blue Door Cafe", scopes: ["orders:write", "read"] };
const SUPPLIER = { company: "Corner Cup Cafes", partner: "Dairy Fresh Co", scopes: ["invoices:write", "read"] };
const PRODUCTS = [
  { sku: "EB-1", name: "House espresso blend", unit: "bag", unit_price: "18.0000", currency: "USD" },
  { sku: "EB-2", name: "Decaf Colombia", unit: "bag", unit_price: "19.5000", currency: "USD" },
];
const PO = { number: "PO-2026-0007", status: "sent", currency: "USD", lines: [
  { line_no: 1, description: "Whole milk", quantity: "20.000", unit: "l", unit_price: "1.2000", received_quantity: "0" },
  { line_no: 2, description: "Oat milk", quantity: "10.000", unit: "l", unit_price: "2.0000", received_quantity: "0" },
] };

type Call = { method: string; path: string; key: string | null; body?: Record<string, unknown> };

function partnerSystem(me: object) {
  const calls: Call[] = [];
  const sent: object[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const method = init?.method ?? "GET";
    calls.push({ method, path, key: headers["X-API-Key"] ?? null, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (headers["X-API-Key"] !== "ssk_good_key") return json({ detail: "Unknown API key" }, 401);
    if (path.endsWith("/me")) return json(me);
    if (path.endsWith("/products")) return json(PRODUCTS);
    if (path.endsWith("/purchase-orders")) return json([PO]);
    if (path.endsWith("/orders") && method === "POST") {
      const order = { id: "so9", number: "SO-2026-0009", order_reference: "PO-1", status: "new", currency: "USD",
                      total: "36.00", rejection_reason: null, created_at: "2026-12-05T10:00:00Z" };
      sent.push(order);
      return json(order, 201);
    }
    if (path.endsWith("/invoices") && method === "POST") {
      return json({ id: "si9", number: "SI-2026-0009", invoice_number: "INV-1", purchase_order_number: PO.number,
                    status: "in_review", currency: "USD", invoice_total: "24.00", paid_amount: null, rejection_reason: null,
                    created_at: "2026-12-05T10:00:00Z" }, 201);
    }
    if (path.endsWith("/orders") || path.endsWith("/invoices")) return json(path.endsWith("/orders") ? sent : []);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderPortal() {
  return render(<MemoryRouter initialEntries={["/partner-portal"]}><App /></MemoryRouter>);
}

async function connect(key: string) {
  await userEvent.type(await screen.findByLabelText("Partner API key"), key);
  await userEvent.click(screen.getByRole("button", { name: "Connect" }));
}

afterEach(() => vi.unstubAllGlobals());

describe("Partner demo page", () => {
  it("opens without a SupplySense sign-in and refuses a wrong key", async () => {
    const calls = partnerSystem(CUSTOMER);
    renderPortal();
    await connect("ssk_wrong");
    expect(await screen.findByRole("alert")).toHaveTextContent("Unknown API key");
    expect(calls.some((c) => c.path.includes("/auth/session") || c.path.endsWith("/api/me"))).toBe(false);
  });

  it("sends a customer's order picked from the supplier's catalogue", async () => {
    const calls = partnerSystem(CUSTOMER);
    renderPortal();
    await connect("ssk_good_key");
    expect(await screen.findByText(/Connected as/)).toHaveTextContent("Blue Door Cafe");
    await screen.findByRole("option", { name: /EB-1 · House espresso blend/ });
    const quantity = screen.getByLabelText("Quantity 1");
    await userEvent.clear(quantity);
    await userEvent.type(quantity, "2");
    await userEvent.click(screen.getByRole("button", { name: /Send order/ }));

    const post = calls.find((c) => c.method === "POST" && c.path === "/partner-api/v1/orders")!;
    expect(post.key).toBe("ssk_good_key");
    expect(post.body?.lines).toEqual([{ sku: "EB-1", quantity: "2" }]);
    const row = (await screen.findByText("SO-2026-0009")).closest("tr")!;
    expect(within(row).getByText("Waiting for approval")).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Send an invoice/ })).not.toBeInTheDocument();
  });

  it("sends a supplier's invoice against one of the buyer's purchase orders", async () => {
    const calls = partnerSystem(SUPPLIER);
    renderPortal();
    await connect("ssk_good_key");
    expect(await screen.findByText("Lines on PO-2026-0007")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Bill line 2"));  // only the milk was delivered
    await userEvent.click(screen.getByRole("button", { name: /Send invoice/ }));

    const post = calls.find((c) => c.method === "POST" && c.path === "/partner-api/v1/invoices")!;
    expect(post.body).toMatchObject({ purchase_order_number: "PO-2026-0007", lines: [{ line_no: 1, quantity: "20", unit_price: "1.2" }] });
  });
});
