import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";

function mockServer(routes: Record<string, { status?: number; body: unknown }>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      const route = routes[path];
      if (!route) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
      return new Response(JSON.stringify(route.body), { status: route.status ?? 200 });
    }),
  );
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

const dana = {
  user: { id: "1", username: "dana", email: "dana@books-by-dana.example", name: "Dana Reed" },
  platform_admin: false,
  companies: [
    { alias: "corner-cup", name: "Corner Cup Cafes", roles: ["ap"] },
    { alias: "ember-roasters", name: "Ember Roasters", roles: ["ar"] },
  ],
};

const danaSignedIn = {
  "/auth/session": { body: { authenticated: true } },
  "/api/me": { body: dana },
  "/api/companies/ember-roasters/me": { body: { company: dana.companies[1], user: dana.user } },
};

afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("shows the public landing page when there is no session", async () => {
    mockServer({ "/auth/session": { body: { authenticated: false } } });
    renderAt("/c/ember-roasters");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/purchase order to payment/i);
    expect(screen.getAllByRole("button", { name: /sign in/i }).length).toBeGreaterThan(0);
  });

  it("opens the company in the address with the person's roles there", async () => {
    mockServer(danaSignedIn);
    renderAt("/c/ember-roasters");
    expect(await screen.findByRole("heading", { name: "Ember Roasters" })).toBeInTheDocument();
    expect(screen.getAllByText("Accounts receivable").length).toBeGreaterThan(0);
  });

  it("lists every company of the person in the company switcher", async () => {
    mockServer(danaSignedIn);
    renderAt("/c/ember-roasters");
    await screen.findByRole("heading", { name: "Ember Roasters" });
    await userEvent.click(screen.getByRole("button", { name: "Switch company" }));
    const menu = await screen.findByRole("menu");
    expect(within(menu).getAllByRole("menuitem").map((item) => item.textContent)).toEqual([
      "CCCorner Cup Cafes",
      "EREmber Roasters",
    ]);
  });

  it("shows the server's refusal for a company the person does not belong to", async () => {
    mockServer({
      ...danaSignedIn,
      "/api/companies/acme/me": { status: 403, body: { detail: "You are not a member of this company" } },
    });
    renderAt("/c/acme");
    expect(await screen.findByText("You are not a member of this company")).toBeInTheDocument();
  });

  it("shows the platform admin page to an admin with no company", async () => {
    mockServer({
      "/auth/session": { body: { authenticated: true } },
      "/api/me": { body: { ...dana, platform_admin: true, companies: [] } },
    });
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "Platform administration" })).toBeInTheDocument();
  });
});
