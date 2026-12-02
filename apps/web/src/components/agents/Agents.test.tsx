import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AgentsPanel } from "@/components/agents/AgentsPanel";
import { agentsForRoles, AgentTeam } from "@/components/agents/agentStyle";
import { NoCompany } from "@/components/NoCompany";

const COMPANY = { alias: "ember", name: "Ember Roasters", roles: ["owner" as const] };
const SETTINGS = { platform_cloud_enabled: true, cloud_opt_in: false, use_cloud: false,
                   provider: "Local model (Qwen)", can_change: true };
const WAITING = {
  thread_id: "t-1", status: "waiting", answer: null, sources: [], model: "Local model (Qwen)",
  approval: { id: "i-1", kind: "approve_supplier_invoice", title: "Approve for payment", agent: "Payables agent",
              summary: "Approve SI-00001 from Bean Brothers: pay EUR 400.00." },
  steps: [{ agent: "supervisor", kind: "delegate", detail: "→ Payables agent: Approve SI-00001" }],
};
const DONE = {
  thread_id: "t-1", status: "done", answer: "SI-00001 is approved for EUR 400.00.", approval: null, sources: [],
  model: "Local model (Qwen)",
  steps: [{ agent: "payables", kind: "approval", detail: "Approved: Approve SI-00001" },
          { agent: "payables", kind: "action", detail: "Approve for payment: done" },
          { agent: "supervisor", kind: "answer", detail: "Answered the person" }],
};

type Call = { method: string; path: string; body?: any };

function mockServer(firstRun: unknown = WAITING, status = 200) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, path, body });
    const json = (data: unknown, code = 200) => new Response(JSON.stringify(data), { status: code });
    if (path === "/agents/runs") {
      return status === 200 ? json(firstRun) : json({ detail: "The AI model is not available right now (is Ollama running?)" }, status);
    }
    if (path.startsWith("/agents/runs/")) return json(DONE);
    if (path.endsWith("/ai-settings") && method === "PUT") return json({ ...SETTINGS, cloud_opt_in: body.cloud_opt_in, use_cloud: body.cloud_opt_in, provider: "Cloud model" });
    if (path.endsWith("/ai-settings")) return json(SETTINGS);
    if (path === "/api/platform/ai-settings") return json({ cloud_enabled: method === "PUT" ? body.cloud_enabled : false, provider: "Cloud model" });
    return json({ detail: "not found" }, 404);
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

async function openAndAsk(question: string) {
  const user = userEvent.setup();
  render(<AgentsPanel company={COMPANY} />);
  await user.click(screen.getByRole("button", { name: /ask supplysense/i }));
  await user.type(screen.getByLabelText("Your question"), `${question}{Enter}`);
  return user;
}

describe("Agents panel", () => {
  it("shows the approval card and continues the same run after Approve", async () => {
    const calls = mockServer();
    const user = await openAndAsk("Approve Bean Brothers' invoice");
    const card = await screen.findByRole("group", { name: "Approve for payment" });
    expect(within(card).getByText("Payables agent asks for approval")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/agents/runs")!.body).toEqual({ company: "ember", message: "Approve Bean Brothers' invoice", thread_id: null, agent: null });
    expect(screen.getByLabelText("Your question")).toBeDisabled();

    await user.click(within(card).getByRole("button", { name: /approve/i }));
    expect(await screen.findByText("SI-00001 is approved for EUR 400.00.")).toBeInTheDocument();
    expect(within(card).getByText("Approved")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/agents/runs/t-1/resume")!.body).toEqual({ company: "ember", approved: true });
    expect(screen.getByLabelText("Your question")).not.toBeDisabled();
  });

  it("rejecting sends approved: false", async () => {
    const calls = mockServer();
    const user = await openAndAsk("Approve it");
    const card = await screen.findByRole("group", { name: "Approve for payment" });
    await user.click(within(card).getByRole("button", { name: /reject/i }));
    expect(await within(card).findByText("Rejected")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/agents/runs/t-1/resume")!.body.approved).toBe(false);
  });

  it("shows how the agents worked and continues the conversation", async () => {
    const calls = mockServer(DONE);
    const user = await openAndAsk("first question");
    expect(await screen.findByText("SI-00001 is approved for EUR 400.00.")).toBeInTheDocument();
    expect(screen.getByText("How the agents worked (3 steps)")).toBeInTheDocument();
    expect(screen.getAllByText("Payables agent", { selector: "span" })).toHaveLength(2);
    await user.type(screen.getByLabelText("Your question"), "and then?{Enter}");
    await screen.findAllByText("SI-00001 is approved for EUR 400.00.");
    expect(calls.filter((c) => c.path === "/agents/runs")[1].body.thread_id).toBe("t-1");
  });

  it("shows a clear message when the model is down", async () => {
    mockServer(WAITING, 503);
    await openAndAsk("hello");
    expect(await screen.findByText(/is Ollama running/)).toBeInTheDocument();
  });

  it("lets the owner opt in to the cloud model when the platform offers it", async () => {
    const calls = mockServer();
    const user = userEvent.setup();
    render(<AgentsPanel company={COMPANY} />);
    await user.click(screen.getByRole("button", { name: /ask supplysense/i }));
    expect(await screen.findByText("Model: Local model (Qwen)")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox"));
    expect(await screen.findByText("Model: Cloud model")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "PUT")!.body).toEqual({ cloud_opt_in: true });
  });
});

describe("Platform cloud AI switch", () => {
  it("lets the platform admin offer the cloud model", async () => {
    const calls = mockServer();
    const user = userEvent.setup();
    render(<MemoryRouter><NoCompany me={{ user: { id: "u", username: "admin", email: null, name: null }, platform_admin: true, companies: [] }} /></MemoryRouter>);
    await user.click(await screen.findByRole("checkbox"));
    expect(calls.find((c) => c.method === "PUT")).toEqual({ method: "PUT", path: "/api/platform/ai-settings", body: { cloud_enabled: true } });
  });
});

describe("Agents by role", () => {
  it("offers each person only the specialists their roles work with", () => {
    expect(agentsForRoles(["ap"])).toEqual(["payables"]);
    expect(agentsForRoles(["ar", "sales"])).toEqual(["collections", "sales"]);
    expect(agentsForRoles(["viewer"])).toEqual(["collections", "payables", "procurement", "sales"]);
  });
});

describe("Talking to one agent directly", () => {
  it("an agent's card opens the chat with that agent, and questions go only to it", async () => {
    const calls = mockServer(DONE);
    const user = userEvent.setup();
    render(<><AgentsPanel company={COMPANY} /><AgentTeam /></>);
    await user.click(screen.getByRole("button", { name: "Chat with the Collections agent" }));
    expect(await screen.findByRole("heading", { name: /collections agent/i })).toBeInTheDocument();
    await user.click(screen.getByText("Who should we chase first today?"));
    await screen.findByText("SI-00001 is approved for EUR 400.00.");
    expect(calls.find((c) => c.path === "/agents/runs")!.body.agent).toBe("collections");
    await user.click(screen.getByRole("button", { name: "All agents" }));
    expect(screen.getByText("Which supplier invoices are in exception, and why?")).toBeInTheDocument();  // new conversation
  });
});
