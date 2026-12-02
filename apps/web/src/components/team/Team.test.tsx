import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompanyHome } from "@/components/CompanyHome";
import { CompaniesPage } from "@/components/platform/PlatformPages";
import { TeamPage } from "@/components/team/TeamPage";

const TEAM = {
  can_manage: true,
  members: [
    { user_id: "u-d", name: "Dana Reed", email: "dana@x.example", roles: ["ar"], is_you: false },
    { user_id: "u-p", name: "Priya Shah", email: "priya@x.example", roles: ["owner"], is_you: true },
  ],
  limits: [{ role: "buyer", setting: "po_approval_limit", label: "Purchase orders above this need approval",
             unit: "amount", value: "1000", default: "1000" }],
};

type Call = { method: string; path: string; body?: any };

function mockServer(routes: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, path, body });
    const key = Object.keys(routes).find((k) => path.startsWith(k.split(" ").pop()!) && (!k.includes(" ") || k.startsWith(method)));
    return key ? new Response(JSON.stringify(typeof routes[key] === "function" ? (routes[key] as any)(body) : routes[key]), { status: 200 })
               : new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

function at(path: string, route: string, element: React.ReactNode) {
  render(<MemoryRouter initialEntries={[path]}><Routes><Route path={route} element={element} /></Routes></MemoryRouter>);
  return userEvent.setup();
}

describe("Team & roles", () => {
  it("owner changes a member's roles and a limit", async () => {
    const calls = mockServer({
      "PUT /api/companies/ember/team/": (body: any) => ({ ...TEAM, members: [{ ...TEAM.members[0], roles: body.roles }, TEAM.members[1]] }),
      "PUT /api/companies/ember/role-settings/": { ...TEAM, limits: [{ ...TEAM.limits[0], value: "2500" }] },
      "GET /api/companies/ember/team": TEAM,
    });
    const user = at("/c/ember/team", "/c/:alias/team", <TeamPage />);
    const row = (await screen.findByText("Dana Reed")).closest("tr")!;
    await user.click(within(row).getByRole("button", { name: /change roles/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("checkbox", { name: "Buyer" }));
    await user.click(within(dialog).getByRole("button", { name: /save roles/i }));
    expect(calls.find((c) => c.path === "/api/companies/ember/team/u-d/roles")!.body).toEqual({ roles: ["ar", "buyer"] });

    const limit = screen.getByLabelText("Purchase orders above this need approval");
    await user.clear(limit);
    await user.type(limit, "2500");
    await user.click(screen.getByRole("button", { name: /save purchase orders/i }));
    expect(calls.find((c) => c.path === "/api/companies/ember/role-settings/buyer/po_approval_limit")!.body).toEqual({ value: "2500" });
  });

  it("members without owner or admin only look", async () => {
    mockServer({ "GET /api/companies/ember/team": { ...TEAM, can_manage: false } });
    at("/c/ember/team", "/c/:alias/team", <TeamPage />);
    await screen.findByText("Dana Reed");
    expect(screen.queryByRole("button", { name: /change roles/i })).toBeNull();
    expect(screen.getByLabelText("Purchase orders above this need approval")).toBeDisabled();
  });
});

describe("Platform companies", () => {
  it("suspends a company", async () => {
    const company = { alias: "ember", name: "Ember Roasters", status: "active", members: 3, cloud_ai_opt_in: false, created_at: "2026-11-01T00:00:00Z" };
    const calls = mockServer({
      "PUT /api/platform/companies/": [{ ...company, status: "suspended" }],
      "GET /api/platform/companies": [company],
    });
    const user = at("/companies", "/companies", <CompaniesPage />);
    await user.click(await screen.findByRole("button", { name: "Suspend" }));
    expect(await screen.findByText("Suspended")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ status: "suspended" });
  });
});

describe("Company home", () => {
  it("shows the real numbers and what needs attention", async () => {
    mockServer({
      "GET /api/companies/ember/me": { company: { alias: "ember", name: "Ember Roasters", roles: ["owner"] }, user: {} },
      "GET /api/companies/ember/collections": { total_outstanding: "300", overdue_outstanding: "200", buckets: {}, risk_model: null, as_of: "2026-12-02",
                                                invoices: [{ currency: "USD", days_overdue: 9 }, { currency: "USD", days_overdue: -2 }] },
      "GET /api/companies/ember/supplier-invoices": [{ status: "exception", amount_to_pay: "40", currency: "USD" }, { status: "paid", amount_to_pay: "90", currency: "USD" }],
      "GET /api/companies/ember/disputes": [{ status: "open" }, { status: "resolved" }],
      "GET /agents/studio/runs": [{ id: "r" }],
    });
    const me = { user: { id: "u", username: "priya", email: null, name: "Priya Shah" }, platform_admin: false, companies: [] };
    at("/c/ember", "/c/:alias", <CompanyHome me={me} />);
    expect(await screen.findByText("$300.00")).toBeInTheDocument();
    expect(screen.getByText("$200.00")).toBeInTheDocument();
    expect(screen.getByText("$40.00")).toBeInTheDocument();
    const approvals = screen.getByText("Agent actions waiting for approval").closest("button")!;
    expect(within(approvals).getByText("1")).toBeInTheDocument();
  });
});

describe("Inviting a person", () => {
  it("sends name, email and roles", async () => {
    const calls = mockServer({
      "POST /api/companies/ember/team/invite": { team: TEAM, email_sent: true },
      "GET /api/companies/ember/team": TEAM,
    });
    const user = at("/c/ember/team", "/c/:alias/team", <TeamPage />);
    await user.click(await screen.findByRole("button", { name: /invite a person/i }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Name"), "Sam Lee");
    await user.type(within(dialog).getByLabelText("Email"), "sam@ember.example");
    await user.click(within(dialog).getByRole("checkbox", { name: "Accounts payable" }));
    await user.click(within(dialog).getByRole("button", { name: /send invitation/i }));
    expect(calls.find((c) => c.method === "POST")!.body).toEqual({ name: "Sam Lee", email: "sam@ember.example", roles: ["viewer", "ap"] });
  });
});
