import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";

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

afterEach(() => vi.unstubAllGlobals());

describe("App", () => {
  it("shows the sign-in page when there is no session", async () => {
    mockServer({ "/auth/session": { body: { authenticated: false } } });
    renderAt("/");
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("opens the company in the address with the person's roles there", async () => {
    mockServer({
      "/auth/session": { body: { authenticated: true } },
      "/api/me": { body: dana },
      "/api/companies/ember-roasters/me": { body: { company: dana.companies[1], user: dana.user } },
    });
    renderAt("/c/ember-roasters");
    expect(await screen.findByRole("heading", { name: "Ember Roasters" })).toBeInTheDocument();
    expect(screen.getByText("Accounts receivable")).toBeInTheDocument();
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Corner Cup Cafes",
      "Ember Roasters",
    ]);
  });

  it("shows the server's refusal for a company the person does not belong to", async () => {
    mockServer({
      "/auth/session": { body: { authenticated: true } },
      "/api/me": { body: dana },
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
