import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DisputeDetail } from "@/components/disputes/DisputeDetail";
import { DisputesPage } from "@/components/disputes/DisputesPage";

const BASE = {
  id: "d1", number: "DSP-2026-0001", status: "open", escalated: false, reason: "short_delivery", currency: "USD",
  invoice_total: "555.00", claimed_amount: "37.00", proposed_credit: null, agreed_credit: null,
  purchase_order_number: "PO-2026-0004", raised_at: "2026-11-30T10:00:00Z", updated_at: "2026-11-30T10:00:00Z",
};
const AS_SELLER = { ...BASE, side: "seller", other_company: "Corner Cup Cafes", invoice_number: "INV-2026-0001", invoice_id: "ci1" };
const AS_BUYER = { ...BASE, side: "buyer", other_company: "Ember Roasters", invoice_number: "SI-2026-0001", invoice_id: "si1" };

const DETAIL = {
  description: "Only 28 of 30 bags arrived", buyer_name: "Corner Cup Cafes", seller_name: "Ember Roasters",
  supplier_invoice_number: "SI-2026-0001", customer_invoice_number: "INV-2026-0001", resolved_at: null,
  credit_note_limit: "500",
  events: [{ id: "e1", side: "buyer", user_name: "Maya", kind: "raised", amount: "37.00", message: "Only 28 of 30 bags arrived",
             created_at: "2026-11-30T10:00:00Z" }],
};

type Call = { method: string; path: string; body?: unknown };

function mockServer(company: string, roles: string[], dispute: object) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path, body: init?.body ? JSON.parse(init.body as string) : undefined });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "x", name: company, roles }, user: {} });
    if (path.endsWith("/disputes")) return json([dispute]);
    if (path.endsWith("/propose")) return json({ ...dispute, ...DETAIL, status: "proposed", proposed_credit: "37.00", waiting_for: "buyer" });
    if (path.endsWith("/accept")) return json({ ...dispute, ...DETAIL, status: "resolved", agreed_credit: "37.00", waiting_for: null });
    if (path.includes("/disputes/")) return json({ ...DETAIL, ...dispute });
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/c/:alias/disputes" element={<DisputesPage />} />
        <Route path="/c/:alias/disputes/:id" element={<DisputeDetail />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Disputes", () => {
  it("shows the seller what is waiting for it", async () => {
    mockServer("Ember Roasters", ["ar"], AS_SELLER);
    renderAt("/c/ember/disputes");
    await userEvent.click(await screen.findByRole("tab", { name: /Waiting for us \(1\)/ }));
    const row = screen.getByText("DSP-2026-0001").closest("tr")!;
    expect(within(row).getByText("Seller")).toBeInTheDocument();
    expect(within(row).getByText("Short delivery")).toBeInTheDocument();
  });

  it("lets the seller propose a credit with a message", async () => {
    const calls = mockServer("Ember Roasters", ["ar"], { ...AS_SELLER, waiting_for: "seller" });
    renderAt("/c/ember/disputes/d1");
    await userEvent.click(await screen.findByRole("button", { name: /Propose a credit/ }));
    expect(screen.getByLabelText("Credit")).toHaveValue(37);
    await userEvent.type(screen.getByLabelText("Message"), "Sorry about the bags");
    await userEvent.click(screen.getByRole("button", { name: "Send proposal" }));
    expect(calls.find((c) => c.path.endsWith("/propose"))?.body).toEqual({ credit: "37.00", message: "Sorry about the bags" });
  });

  it("lets the buyer accept a proposal", async () => {
    const calls = mockServer("Corner Cup Cafes", ["ap"], { ...AS_BUYER, status: "proposed", proposed_credit: "37.00", waiting_for: "buyer" });
    renderAt("/c/corner/disputes/d1");
    await userEvent.click(await screen.findByRole("button", { name: /Accept \$37.00/ }));
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/disputes/d1/accept"))).toBe(true);
    expect(await screen.findByText("Resolved")).toBeInTheDocument();
  });

  it("only owners act once a dispute is escalated", async () => {
    mockServer("Ember Roasters", ["ar"], { ...AS_SELLER, escalated: true, waiting_for: "seller" });
    renderAt("/c/ember/disputes/d1");
    expect(await screen.findByText(/only owners and admins/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Propose a credit/ })).not.toBeInTheDocument();
  });
});
