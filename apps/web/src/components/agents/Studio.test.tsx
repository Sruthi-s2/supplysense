import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { StudioPage } from "@/components/agents/StudioPage";

const WAITING_RUN = {
  id: "r-1", kind: "workflow", workflow: "morning-collections", title: "Morning collections", status: "waiting",
  started_by: "workflow", created_at: "2026-12-02T13:00:00Z", updated_at: "2026-12-02T13:00:05Z",
};
const DETAIL = {
  ...WAITING_RUN, conversation: [{ question: "Scheduled workflow", answer: null }],
  steps: [{ agent: "supervisor", kind: "delegate", detail: "→ Collections agent: review overdue invoices" }],
  approval: { id: "i-1", kind: "send_reminders", title: "Send payment reminders", agent: "Collections agent",
              summary: "Email 3 due reminder(s) to Bramble Lane Gifts." },
};
const WORKFLOWS = {
  timezone: "America/New_York", scheduler: true,
  workflows: [{ key: "morning-collections", name: "Morning collections", agent: "collections",
                description: "Ranks overdue customers.", enabled: false, run_at: "08:00",
                last_run: { id: "r-1", status: "waiting", created_at: "2026-12-02T13:00:00Z" }, can_change: true }],
};

type Call = { method: string; path: string; body?: any };

function mockServer() {
  const calls: Call[] = [];
  let decided = false;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, path, body });
    const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
    if (path.startsWith("/agents/studio/runs/")) return json(DETAIL);
    if (path.startsWith("/agents/studio/runs")) return json(decided ? [{ ...WAITING_RUN, status: "done" }] : [WAITING_RUN]);
    if (path.startsWith("/agents/studio/workflows/") && method === "PUT") {
      return json({ ...WORKFLOWS, workflows: [{ ...WORKFLOWS.workflows[0], enabled: body.enabled, run_at: body.run_at }] });
    }
    if (path.includes("/run?")) return json({ thread_id: "r-2", status: "waiting" });
    if (path.startsWith("/agents/studio/workflows")) return json(WORKFLOWS);
    if (path.startsWith("/agents/runs/")) { decided = true; return json({ thread_id: "r-1", status: "done", answer: "Sent." }); }
    return new Response("{}", { status: 404 });
  }));
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

function renderStudio() {
  render(
    <MemoryRouter initialEntries={["/c/giftwell/agents"]}>
      <Routes><Route path="/c/:alias/agents" element={<StudioPage />} /></Routes>
    </MemoryRouter>,
  );
  return userEvent.setup();
}

describe("Agent Studio", () => {
  it("lists waiting approvals and approves one", async () => {
    const calls = mockServer();
    const user = renderStudio();
    const card = await screen.findByRole("group", { name: "Send payment reminders" });
    expect(screen.getByRole("tab", { name: /approvals \(1\)/i })).toBeInTheDocument();
    expect(within(card).getByText("Email 3 due reminder(s) to Bramble Lane Gifts.")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: /approve/i }));
    expect(await screen.findByText("Nothing is waiting for approval.")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/agents/runs/r-1/resume")!.body).toEqual({ company: "giftwell", approved: true });
  });

  it("turns a workflow on and runs it now", async () => {
    const calls = mockServer();
    const user = renderStudio();
    await user.click(await screen.findByRole("tab", { name: "Workflows" }));
    await user.click(screen.getByRole("checkbox", { name: "Morning collections on" }));
    const put = calls.find((c) => c.method === "PUT")!;
    expect(put.path).toBe("/agents/studio/workflows/morning-collections?company=giftwell");
    expect(put.body).toEqual({ enabled: true, run_at: "08:00" });
    await user.click(screen.getByRole("button", { name: /run now/i }));
    expect(calls.some((c) => c.method === "POST" && c.path === "/agents/studio/workflows/morning-collections/run?company=giftwell")).toBe(true);
  });

  it("shows a run's trace from the history", async () => {
    mockServer();
    const user = renderStudio();
    await user.click(await screen.findByRole("tab", { name: "Run history" }));
    await user.click(screen.getByText("Morning collections"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("How the agents worked (1 steps)")).toBeInTheDocument();
    expect(within(dialog).getByText(/Waiting:/)).toBeInTheDocument();
  });
});
