import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PartnersPage } from "@/components/partners/PartnersPage";

const PARTNERS = [
  { id: "p1", name: "Blue Door Cafe", is_customer: true, is_supplier: false, connection_status: "offline",
    contact_email: "accounts@bluedoor.example", currency: "USD", payment_terms_days: 30, credit_limit: "2500.00", status: "active" },
  { id: "p2", name: "Corner Cup Cafes", is_customer: true, is_supplier: true, connection_status: "connected",
    contact_email: null, currency: "USD", payment_terms_days: 30, credit_limit: null, status: "active" },
  { id: "p3", name: "Highland Coffee Growers", is_customer: false, is_supplier: true, connection_status: "offline",
    contact_email: null, currency: "USD", payment_terms_days: 45, credit_limit: null, status: "active" },
];
const INCOMING = {
  id: "r1", direction: "incoming", other_company: { alias: "bean-co", name: "Bean Co" }, other_is_customer: false,
  other_is_supplier: true, status: "pending", message: "Let's connect", created_at: "2026-11-30T10:00:00Z",
};

const ANSWERED = {
  id: "r2", direction: "outgoing", other_company: { alias: "highland", name: "Highland Coffee Growers" },
  other_is_customer: false, other_is_supplier: true, status: "accepted", message: null,
  created_at: "2026-11-30T10:00:00Z", responded_at: new Date().toISOString(),
};

const KEY = { id: "k1", prefix: "1a2b3c4d5e", scopes: ["orders:write", "read"], expires_at: "2027-12-05T00:00:00Z",
  revoked_at: null, last_used_at: null, created_at: "2026-12-05T00:00:00Z", active: true };
let keys: unknown[] = [];

function mockServer(roles: string[], calls: { method: string; path: string }[] = [], requests: unknown[] = [INCOMING]) {
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    calls.push({ method, path });
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
    if (path.endsWith("/me")) return json({ company: { alias: "ember", name: "Ember Roasters", roles }, user: {} });
    if (path.endsWith("/api-keys/calls")) return json([]);
    if (path.endsWith("/api-keys") && method === "POST") return json({ ...KEY, key: "ssk_1a2b3c4d5e_secret" }, 201);
    if (path.endsWith("/api-keys")) return json(keys);
    if (path.includes("/partners")) return json(PARTNERS);
    if (path.endsWith("/connections")) return json(requests);
    if (path.endsWith("/accept")) return json({ ...INCOMING, status: "accepted" });
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/c/ember/partners"]}>
      <Routes><Route path="/c/:alias/partners" element={<PartnersPage />} /></Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("Partners page", () => {
  it("lists partners with their type and connection", async () => {
    mockServer(["owner"]);
    renderPage();
    const row = (await screen.findByText("Corner Cup Cafes")).closest("tr")!;
    expect(within(row).getByText("Customer")).toBeInTheDocument();
    expect(within(row).getByText("Supplier")).toBeInTheDocument();
    expect(within(row).getByText("Connected")).toBeInTheDocument();
    expect(screen.getByText("$2,500")).toBeInTheDocument();
  });

  it("filters by tab and search", async () => {
    mockServer(["owner"]);
    renderPage();
    await screen.findByText("Blue Door Cafe");
    await userEvent.click(screen.getByRole("tab", { name: /Suppliers/ }));
    expect(screen.queryByText("Blue Door Cafe")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search partners"), "highland");
    expect(screen.getByText("Highland Coffee Growers")).toBeInTheDocument();
    expect(screen.queryByText("Corner Cup Cafes")).not.toBeInTheDocument();
  });

  it("lets an owner accept a request", async () => {
    const calls = mockServer(["owner"]);
    renderPage();
    expect(await screen.findByText("Bean Co wants to connect with you")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/connections/r1/accept"))).toBe(true);
  });

  it("shows no add, connect or answer buttons to other roles", async () => {
    mockServer(["ar"]);
    renderPage();
    await screen.findByText("Blue Door Cafe");
    expect(screen.queryByRole("button", { name: /Add partner/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Connect company/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept" })).not.toBeInTheDocument();
  });

  it("checks the form before sending", async () => {
    const calls = mockServer(["owner"]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Add partner/ }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Add partner" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter the partner's name.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows a received request as a banner with Accept and Decline", async () => {
    mockServer(["admin"]);
    renderPage();
    const banner = await screen.findByRole("region", { name: "Connection request from Bean Co" });
    expect(within(banner).getByText("Bean Co wants to connect with you")).toBeInTheDocument();
    expect(within(banner).getByRole("button", { name: "Accept" })).toBeInTheDocument();
    expect(within(banner).getByRole("button", { name: "Decline" })).toBeInTheDocument();
  });

  it("tells the sender the request was accepted, until the banner is closed", async () => {
    mockServer(["owner"], [], [ANSWERED]);
    renderPage();
    const banner = await screen.findByRole("region", { name: "Answer from Highland Coffee Growers" });
    expect(banner).toHaveTextContent("Highland Coffee Growers accepted your request");
    await userEvent.click(within(banner).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: "Answer from Highland Coffee Growers" })).not.toBeInTheDocument();
  });

  it("calls partners that are not on SupplySense by that name", async () => {
    mockServer(["owner"]);
    renderPage();
    const row = (await screen.findByText("Blue Door Cafe")).closest("tr")!;
    expect(within(row).getByText("Not on SupplySense")).toBeInTheDocument();
  });

  it("lets an owner give a partner's system an API key, shown once", async () => {
    keys = [];
    const calls = mockServer(["owner"]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Blue Door Cafe" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: /API access/ }));
    const dialog = await screen.findByRole("dialog");
    keys = [KEY];
    await userEvent.click(await within(dialog).findByRole("button", { name: "Create key" }));
    expect(await within(dialog).findByLabelText("New API key")).toHaveTextContent("ssk_1a2b3c4d5e_secret");
    expect(within(dialog).getByText(/shown only once/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/partners/p1/api-keys"))).toBe(true);
  });

  it("offers no API access for connected partners", async () => {
    mockServer(["owner"]);
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Actions for Corner Cup Cafes" }));
    expect(await screen.findByRole("menuitem", { name: /Edit/ })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /API access/ })).not.toBeInTheDocument();
  });
});
