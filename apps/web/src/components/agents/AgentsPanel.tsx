import { BookOpen, Check, Cloud, Cpu, Loader2, MessageSquarePlus, Send, Sparkles, X } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import {
  type AgentRun,
  type AgentStep,
  agentsApi,
  ApiError,
  type Company,
  type CompanyAiSettings,
} from "@/api";
import { AgentAvatar, agentsForRoles, agentStyle } from "@/components/agents/agentStyle";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";

const EXAMPLES: Record<string, string[]> = {
  all: [
    "Which customer invoices are overdue, and who is most likely to pay late?",
    "Which supplier invoices are in exception, and why?",
    "Which products are low on stock? Draft a purchase order to restock them.",
    "Are there new sales orders waiting for us?",
  ],
  collections: ["Who should we chase first today?", "Send the payment reminders that are due.", "How much is overdue by more than 30 days?"],
  payables: ["Which supplier invoices are in exception, and why?", "What do we owe suppliers this week?", "Should we dispute any invoice?"],
  procurement: ["Which products are low on stock?", "Draft a purchase order to restock what is low.", "Which suppliers did we buy from recently?"],
  sales: ["Are there new orders waiting for us?", "Can we fulfil the new orders from stock?", "Which customer invoices are still open?"],
};

/** Open "Ask SupplySense" from anywhere, optionally straight to one agent (e.g. from an agent's card). */
export function openAgentChat(agent?: string) {
  window.dispatchEvent(new CustomEvent("supplysense:ask", { detail: { agent: agent ?? null } }));
}

export const AGENT_NAMES: Record<string, string> = {
  supervisor: "Supervisor",
  collections: "Collections agent",
  payables: "Payables agent",
  procurement: "Procurement agent",
  sales: "Sales agent",
};

type Decision = "approved" | "rejected" | "deciding";

interface Turn {
  role: "user" | "agents";
  text: string;
  run?: AgentRun;
  decision?: Decision;
  failed?: boolean;
}

// "Ask SupplySense": a supervisor hands each question to specialist agents. When an agent wants to change
// something, the run pauses with an approval card; the agent only acts after the person approves.
export function AgentsPanel({ company }: { company: Company }) {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [settings, setSettings] = useState<CompanyAiSettings | null>(null);
  const [agent, setAgent] = useState<string | null>(null);  // null = everyone (the supervisor routes)
  const end = useRef<HTMLDivElement>(null);

  const waiting = turns.some((t) => t.run?.status === "waiting" && !t.decision);

  useEffect(() => {
    setTurns([]);
    setThreadId(null);
    setSettings(null);
  }, [company.alias]);

  useEffect(() => {
    function onAsk(event: Event) {
      const chosen = (event as CustomEvent<{ agent: string | null }>).detail?.agent ?? null;
      setOpen(true);
      setAgent((current) => {
        if (current !== chosen) { setTurns([]); setThreadId(null); }
        return chosen;
      });
    }
    window.addEventListener("supplysense:ask", onAsk);
    return () => window.removeEventListener("supplysense:ask", onAsk);
  }, []);

  useEffect(() => {
    if (!open || settings) return;
    agentsApi.companySettings(company.alias).then(setSettings).catch(() => undefined);
  }, [open, settings, company.alias]);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [turns, busy]);

  function failed(failure: unknown) {
    const text = failure instanceof ApiError ? failure.message : "The agents are not reachable.";
    setTurns((current) => [...current, { role: "agents", text, failed: true }]);
  }

  function received(run: AgentRun) {
    setThreadId(run.thread_id);
    const text = run.status === "waiting" ? "An agent wants to make a change and is waiting for your approval." : run.answer ?? "";
    setTurns((current) => [...current, { role: "agents", text, run }]);
  }

  async function ask(text: string) {
    const content = text.trim();
    if (!content || busy || waiting) return;
    setTurns((current) => [...current, { role: "user", text: content }]);
    setQuestion("");
    setBusy(true);
    try {
      received(await agentsApi.ask(company.alias, content, threadId, agent));
    } catch (failure) {
      failed(failure);
    } finally {
      setBusy(false);
    }
  }

  async function decide(turnIndex: number, approved: boolean) {
    if (!threadId) return;
    setTurns((current) => current.map((t, i) => (i === turnIndex ? { ...t, decision: "deciding" } : t)));
    setBusy(true);
    try {
      const run = await agentsApi.decide(company.alias, threadId, approved);
      setTurns((current) => current.map((t, i) => (i === turnIndex ? { ...t, decision: approved ? "approved" : "rejected" } : t)));
      received(run);
    } catch (failure) {
      setTurns((current) => current.map((t, i) => (i === turnIndex ? { ...t, decision: undefined } : t)));
      toast.error(failure instanceof ApiError ? failure.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  function newConversation() {
    setTurns([]);
    setThreadId(null);
  }

  function chooseAgent(next: string | null) {
    if (busy || next === agent) return;
    setAgent(next);
    newConversation();
  }

  async function changeCloud(on: boolean) {
    try {
      setSettings(await agentsApi.setCompanyCloud(company.alias, on));
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not change the setting.");
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm">
          <Sparkles aria-hidden="true" /> Ask SupplySense
        </Button>
      </SheetTrigger>
      <SheetContent className="flex w-full flex-col gap-0 sm:max-w-lg">
        <SheetHeader className="border-b">
          <SheetTitle className="flex items-center gap-2">
            {agent ? <AgentAvatar agent={agent} size="sm" /> : <Sparkles className="size-4 text-primary" aria-hidden="true" />}
            {agent ? agentStyle(agent).name : "Ask SupplySense"}
          </SheetTitle>
          <SheetDescription>
            {agent
              ? `${agentStyle(agent).role}. Works on ${company.name}'s data with your permissions and asks before changing anything.`
              : `A supervisor hands your question to the right specialist agents. They use ${company.name}'s data with your permissions, and only make changes you approve.`}
          </SheetDescription>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Who to ask">
            {[null, ...agentsForRoles(company.roles)].map((choice) => (
              <button
                key={choice ?? "all"}
                type="button"
                aria-pressed={agent === choice}
                onClick={() => chooseAgent(choice)}
                className={`flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition ${agent === choice ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted"}`}
              >
                {choice ? agentStyle(choice).name.replace(" agent", "") : "All agents"}
              </button>
            ))}
          </div>
          <div className="flex items-center justify-between gap-2">
            {settings ? <ModelSettings settings={settings} companyName={company.name} onChange={changeCloud} /> : <span />}
            {turns.length > 0 && (
              <Button variant="ghost" size="sm" onClick={newConversation} disabled={busy}>
                <MessageSquarePlus aria-hidden="true" /> New conversation
              </Button>
            )}
          </div>
        </SheetHeader>

        <div className="flex-1 space-y-4 overflow-y-auto p-4" aria-live="polite">
          {turns.length === 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-muted-foreground">Try asking</p>
              {EXAMPLES[agent ?? "all"].map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => void ask(example)}
                  className="w-full rounded-lg border bg-muted/40 px-3 py-2 text-left text-sm hover:bg-muted"
                >
                  {example}
                </button>
              ))}
            </div>
          )}

          {turns.map((turn, index) =>
            turn.role === "user" ? (
              <div key={index} className="flex justify-end">
                <div className="max-w-[85%] rounded-lg bg-primary px-3 py-2 text-sm text-primary-foreground">{turn.text}</div>
              </div>
            ) : (
              <div key={index} className="space-y-2">
                <div className={`whitespace-pre-wrap rounded-lg border px-3 py-2 text-sm ${turn.failed ? "border-destructive/50 text-destructive" : ""}`}>
                  {turn.text}
                </div>
                {turn.run?.approval && (
                  <ApprovalCard
                    run={turn.run}
                    decision={turn.decision}
                    onDecide={(approved) => void decide(index, approved)}
                  />
                )}
                {turn.run && turn.run.steps.length > 0 && <StepsTrace steps={turn.run.steps} />}
                {turn.run && turn.run.sources.length > 0 && (
                  <p className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                    <BookOpen className="size-3" aria-hidden="true" /> Help pages:
                    {turn.run.sources.map((s) => <span key={s.source} className="rounded bg-muted px-1.5">{s.title}</span>)}
                  </p>
                )}
                {turn.run && <p className="text-xs text-muted-foreground">Model: {turn.run.model}</p>}
              </div>
            ),
          )}

          {busy && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" aria-hidden="true" /> The agents are working…
            </p>
          )}
          <div ref={end} />
        </div>

        <form onSubmit={submit} className="space-y-1 border-t p-4">
          {waiting && <p className="text-xs text-muted-foreground">Approve or reject the action above to continue.</p>}
          <div className="flex gap-2">
            <Textarea
              aria-label="Your question"
              placeholder="Ask about orders, invoices, payments, stock…"
              value={question}
              maxLength={2000}
              rows={2}
              disabled={waiting}
              className="min-h-0 resize-none"
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void ask(question);
                }
              }}
            />
            <Button type="submit" size="icon" disabled={busy || waiting || !question.trim()} aria-label="Send">
              <Send aria-hidden="true" />
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}

function ApprovalCard({ run, decision, onDecide }: {
  run: AgentRun;
  decision?: Decision;
  onDecide: (approved: boolean) => void;
}) {
  const approval = run.approval!;
  return (
    <div className="rounded-lg border border-primary/40 bg-primary/5 p-3 text-sm" role="group" aria-label={approval.title}>
      <p className="text-xs text-muted-foreground">{approval.agent} asks for approval</p>
      <p className="font-medium">{approval.title}</p>
      <p className="text-muted-foreground">{approval.summary}</p>
      <div className="mt-2 flex items-center gap-2">
        {!decision && (
          <>
            <Button size="sm" onClick={() => onDecide(true)}>
              <Check aria-hidden="true" /> Approve
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onDecide(false)}>
              <X aria-hidden="true" /> Reject
            </Button>
          </>
        )}
        {decision === "deciding" && <Loader2 className="size-4 animate-spin" aria-label="Working" />}
        {decision === "approved" && <span className="text-xs font-medium text-primary">Approved</span>}
        {decision === "rejected" && <span className="text-xs text-muted-foreground">Rejected</span>}
      </div>
    </div>
  );
}

export function StepsTrace({ steps }: { steps: AgentStep[] }) {
  return (
    <details className="group rounded-lg bg-muted/40 px-3 py-2 text-xs">
      <summary className="cursor-pointer text-muted-foreground">How the agents worked ({steps.length} steps)</summary>
      <ol className="relative mt-3 space-y-3 border-l border-border pl-4">
        {steps.map((step, i) => {
          const style = agentStyle(step.agent);
          return (
            <li key={i} className="relative">
              <span className={`absolute -left-[21px] top-1 size-2.5 rounded-full ring-4 ring-background ${style.dot}`} aria-hidden="true" />
              <span className="font-medium">{AGENT_NAMES[step.agent] ?? step.agent}</span>
              <span className="ml-1.5 rounded bg-background px-1 py-0.5 text-[10px] uppercase tracking-wide text-muted-foreground">{STEP_LABELS[step.kind] ?? step.kind}</span>
              <p className="mt-0.5 text-muted-foreground">{step.detail}</p>
            </li>
          );
        })}
      </ol>
    </details>
  );
}

const STEP_LABELS: Record<string, string> = {
  delegate: "handed over", tool: "looked up", approval: "decision", action: "did", report: "reported", answer: "answered",
};

function ModelSettings({ settings, companyName, onChange }: {
  settings: CompanyAiSettings;
  companyName: string;
  onChange: (on: boolean) => void;
}) {
  const Icon = settings.use_cloud ? Cloud : Cpu;
  return (
    <div className="space-y-2 text-xs text-muted-foreground">
      <p className="flex items-center gap-1.5">
        <Icon className="size-3.5" aria-hidden="true" /> Model: {settings.provider}
      </p>
      {settings.can_change && settings.platform_cloud_enabled && (
        <label className="flex items-center gap-2 text-foreground">
          <Checkbox checked={settings.cloud_opt_in} onCheckedChange={(v) => onChange(v === true)} />
          Use the cloud model for {companyName}
        </label>
      )}
    </div>
  );
}
