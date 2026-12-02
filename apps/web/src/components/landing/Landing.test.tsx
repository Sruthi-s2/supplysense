import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LandingPage } from "@/components/landing/LandingPage";
import { CompaniesPage, DemoRequestsPage, suggestAlias } from "@/components/platform/PlatformPages";

type Call = { method: string; path: string; body?: any };

function mockServer(routes: Record<string, unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, path, body });
    const key = Object.keys(routes).find((k) => {
      const [m, p] = k.includes(" ") ? k.split(" ") : ["GET", k];
      return m === method && path === p;
    });
    if (!key) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    const value = typeof routes[key] === "function" ? (routes[key] as any)(body) : routes[key];
    return new Response(JSON.stringify(value), { status: 200 });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

const REQUEST = {
  id: "r-1", name: "Ana Silva", email: "ana@harbour.example", company_name: "Harbour Foods", job_title: "Finance lead",
  team_size: "11-50", message: "We buy from 40 suppliers.", status: "new", company_alias: null,
  created_at: "2026-12-01T10:00:00Z",
};

describe("Landing page", () => {
  it("tells the story and has no self sign-up", async () => {
    mockServer({ "/auth/demo-account": { available: false } });
    render(<LandingPage />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/purchase order to payment/i);
    for (const agent of ["Collections agent", "Payables agent", "Procurement agent", "Sales agent", "Document agent"]) {
      expect(screen.getByRole("heading", { name: agent })).toBeInTheDocument();
    }
    expect(screen.getByRole("heading", { name: "Agents propose. People approve." })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /financial data/i })).toBeInTheDocument();
    expect(screen.getByText(/There is no self sign-up/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /sign up|create account/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /live demo/i })).not.toBeInTheDocument(); // not set up
  });

  it("Sign in asks where you work and points newcomers to a demo", async () => {
    mockServer({ "/auth/demo-account": { available: false } });
    const user = userEvent.setup();
    render(<LandingPage />);
    await user.click(screen.getAllByRole("button", { name: "Sign in" })[0]!);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /company workspace/i })).toBeInTheDocument();
    expect(within(dialog).getByText(/not on SupplySense yet/)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Staff sign-in" })).toBeInTheDocument();
  });

  it("sends a demo request and thanks the visitor", async () => {
    const calls = mockServer({ "/auth/demo-account": { available: false }, "POST /public/demo-requests": { received: true } });
    const user = userEvent.setup();
    render(<LandingPage />);
    await user.type(screen.getByLabelText("Your name"), "Ana Silva");
    await user.type(screen.getByLabelText("Work email"), "ana@harbour.example");
    await user.type(screen.getByLabelText("Company"), "Harbour Foods");
    await user.selectOptions(screen.getByLabelText(/team size/i), "11-50");
    const form = screen.getByLabelText("Your name").closest("form")!;
    await user.click(within(form).getByRole("button", { name: /request a demo/i }));

    expect(await screen.findByText("Thank you, Ana!")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Ana Silva", email: "ana@harbour.example", company_name: "Harbour Foods", team_size: "11-50",
    });
  });

  it("shows the read-only demo sign-in when it is turned on", async () => {
    mockServer({ "/auth/demo-account": { available: true, username: "demo", password: "Visit-2026" } });
    const user = userEvent.setup();
    render(<LandingPage />);
    await user.click(await screen.findByRole("button", { name: /try the live demo/i }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/read-only/)).toBeInTheDocument();
    expect(within(dialog).getByText("demo")).toBeInTheDocument();
    expect(within(dialog).getByText("Visit-2026")).toBeInTheDocument();
  });
});

describe("Platform onboarding", () => {
  it("lists demo requests and onboards one with its details filled in", async () => {
    const calls = mockServer({
      "/api/platform/demo-requests": [REQUEST],
      "POST /api/platform/companies": {
        email_sent: true,
        company: { alias: "harbour-foods", name: "Harbour Foods", status: "active", members: 1, cloud_ai_opt_in: false,
                   created_at: "2026-12-02T09:00:00Z" },
      },
    });
    render(<MemoryRouter initialEntries={["/demo-requests"]}><Routes>
      <Route path="/demo-requests" element={<DemoRequestsPage />} />
    </Routes></MemoryRouter>);
    const user = userEvent.setup();
    expect(await screen.findByText("Harbour Foods")).toBeInTheDocument();
    expect(screen.getByText("1 new · 1 in total")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Onboard" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("SupplySense ID")).toHaveValue("harbour-foods");
    expect(within(dialog).getByLabelText("Owner's email")).toHaveValue("ana@harbour.example");
    await user.click(within(dialog).getByRole("button", { name: /create company and invite owner/i }));

    await vi.waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "Harbour Foods", alias: "harbour-foods", owner_name: "Ana Silva", owner_email: "ana@harbour.example",
      demo_request_id: "r-1",
    });
  });

  it("marks a request as contacted", async () => {
    const calls = mockServer({
      "/api/platform/demo-requests": [REQUEST],
      "PUT /api/platform/demo-requests/r-1/status": [{ ...REQUEST, status: "contacted" }],
    });
    render(<MemoryRouter><DemoRequestsPage /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Mark contacted" }));
    expect(await screen.findByText("Contacted")).toBeInTheDocument();
    expect(calls.at(-1)).toMatchObject({ method: "PUT", body: { status: "contacted" } });
  });

  it("can onboard a company without a demo request", async () => {
    mockServer({ "/api/platform/companies": [] });
    render(<MemoryRouter><CompaniesPage /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /onboard a company/i }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Company name"), "Crème Café Ltd.");
    expect(within(dialog).getByLabelText("SupplySense ID")).toHaveValue("creme-cafe-ltd");
  });

  it("suggests a SupplySense ID from a company name", () => {
    expect(suggestAlias("  Ember Roasters & Co. ")).toBe("ember-roasters-co");
  });
});
