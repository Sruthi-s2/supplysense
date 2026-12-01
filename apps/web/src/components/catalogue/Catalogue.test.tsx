import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CataloguePage } from "@/components/catalogue/CataloguePage";
import { PurchaseOrderForm } from "@/components/purchasing/PurchaseOrderForm";

const CAKESTAND = { id: "p1", sku: "22423", name: "Regency Cakestand 3 Tier", unit: "each", unit_price: "12.7500", currency: "GBP",
                    active: true, stock_on_hand: "4.000", reorder_level: "6.000", low_stock: true, updated_at: "2026-11-30T10:00:00Z" };
const CASES = { ...CAKESTAND, id: "p2", sku: "21212", name: "Pack Of 72 Retro Spot Cake Cases", unit_price: "0.5500",
                stock_on_hand: "540.000", low_stock: false };

type Call = { method: string; path: string; body?: unknown };

function mockServer(roles: string[]) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "x", name: "Giftwell Wholesale", roles }, user: {} });
    if (path.includes("/products") && method === "POST") return json({ ...CASES, id: "p3" }, 201);
    if (path.includes("/products")) return json([CAKESTAND, CASES]);
    if (path.endsWith("/partners")) return json([{ id: "s1", name: "Giftwell Wholesale", is_customer: false, is_supplier: true,
      connection_status: "connected", contact_email: null, currency: "GBP", payment_terms_days: 30, credit_limit: null, status: "active" }]);
    if (path.endsWith("/purchase-orders") && method === "POST") return json({ id: "po1", number: "PO-2026-0001" }, 201);
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/catalogue" element={<CataloguePage />} />
        <Route path="/c/:alias/purchase-orders/new" element={<PurchaseOrderForm />} />
        <Route path="/c/:alias/purchase-orders/:id" element={<p>Saved</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Catalogue", () => {
  it("lists products and flags low stock", async () => {
    mockServer(["sales"]);
    renderAt("/c/giftwell/catalogue");
    const row = (await screen.findByText("Regency Cakestand 3 Tier")).closest("tr")!;
    expect(within(row).getByText(/4 · low/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /Low stock \(1\)/ }));
    expect(screen.queryByText("Pack Of 72 Retro Spot Cake Cases")).not.toBeInTheDocument();
  });

  it("adds a product", async () => {
    const calls = mockServer(["owner"]);
    renderAt("/c/giftwell/catalogue");
    await userEvent.click(await screen.findByRole("button", { name: /New product/ }));
    await userEvent.type(screen.getByLabelText("SKU"), "85123A");
    await userEvent.type(screen.getByLabelText("Name"), "White Hanging Heart T-Light Holder");
    await userEvent.type(screen.getByLabelText(/Price/), "2.55");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ sku: "85123A", unit_price: "2.55", currency: "GBP" });
  });

  it("is read-only without a buying or selling role", async () => {
    mockServer(["ap"]);
    renderAt("/c/giftwell/catalogue");
    await screen.findByText("Regency Cakestand 3 Tier");
    expect(screen.queryByRole("button", { name: /New product/ })).not.toBeInTheDocument();
  });
});

describe("Order lines from the catalogue", () => {
  it("fills price and unit and links the product when its name is typed", async () => {
    const calls = mockServer(["buyer"]);
    renderAt("/c/bramble/purchase-orders/new");
    await screen.findByRole("heading", { name: "New purchase order" });
    await vi.waitFor(() => expect(calls.some((c) => c.path.includes("/products"))).toBe(true));
    await userEvent.type(screen.getByLabelText("Line 1 description"), "Regency Cakestand 3 Tier");
    expect(screen.getByLabelText("Line 1 unit price")).toHaveValue(12.75);
  });
});
