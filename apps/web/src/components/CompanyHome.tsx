import { AlertTriangle, ArrowLeftRight, Bot, ChevronRight, Clock, FileText, HandCoins, MessageSquareWarning, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { agentsApi, ApiError, ROLE_LABELS, api, rememberCompany, type Company, type Me, type Role } from "@/api";
import { agentsForRoles, AgentTeam } from "@/components/agents/agentStyle";
import { formatMoney } from "@/components/purchasing/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

type State = { kind: "loading" } | { kind: "ready"; company: Company } | { kind: "denied"; message: string };

const ROLE_DESCRIPTIONS: Record<Role, string> = {
  owner: "Everything in the company, including people and settings",
  admin: "People, partners and settings",
  ar: "Customer invoices, incoming payments and collections",
  ap: "Supplier invoices, matching and outgoing payments",
  buyer: "Purchase orders and deliveries",
  sales: "Customers' orders: accepting, shipping",
  viewer: "Read-only access",
};

const KPIS = [
  { key: "receivables", title: "Receivables", hint: "Owed by customers", icon: Wallet, chip: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400" },
  { key: "payables", title: "Payables", hint: "Supplier invoices still to pay", icon: FileText, chip: "bg-violet-500/10 text-violet-600 dark:text-violet-400" },
  { key: "overdue", title: "Overdue", hint: "Owed past the due date", icon: Clock, chip: "bg-rose-500/10 text-rose-600 dark:text-rose-400" },
  { key: "disputes", title: "Open disputes", hint: "Waiting for a decision", icon: MessageSquareWarning, chip: "bg-amber-500/10 text-amber-600 dark:text-amber-400" },
] as const;

const OPEN_PAYABLES = new Set(["received", "matched", "exception", "approved"]);

interface Numbers {
  receivables?: string;
  payables?: string;
  overdue?: string;
  disputes?: string;
  overdueInvoices?: number;
  exceptions?: number;
  approvals?: number;
}

// The home numbers, from the same lists the pages use. Each one is optional: a failing source leaves "—".
async function loadNumbers(alias: string): Promise<Numbers> {
  const [receivables, payables, disputes, waiting] = await Promise.allSettled([
    api.receivables(alias), api.supplierInvoices(alias), api.disputes(alias), agentsApi.runs(alias, "waiting"),
  ]);
  const numbers: Numbers = {};
  if (receivables.status === "fulfilled") {
    const currency = receivables.value.invoices[0]?.currency ?? "USD";
    numbers.receivables = formatMoney(receivables.value.total_outstanding, currency);
    numbers.overdue = formatMoney(receivables.value.overdue_outstanding, currency);
    numbers.overdueInvoices = receivables.value.invoices.filter((i) => i.days_overdue > 0).length;
  }
  if (payables.status === "fulfilled") {
    const open = payables.value.filter((i) => OPEN_PAYABLES.has(i.status));
    const total = open.reduce((sum, i) => sum + Number(i.amount_to_pay), 0);
    numbers.payables = formatMoney(total, open[0]?.currency ?? payables.value[0]?.currency ?? "USD");
    numbers.exceptions = payables.value.filter((i) => i.status === "exception").length;
  }
  if (disputes.status === "fulfilled") {
    numbers.disputes = String(disputes.value.filter((d) => d.status === "open" || d.status === "proposed").length);
  }
  if (waiting.status === "fulfilled") numbers.approvals = waiting.value.length;
  return numbers;
}

export function CompanyHome({ me }: { me: Me }) {
  const { alias = "" } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [numbers, setNumbers] = useState<Numbers>({});
  const navigate = useNavigate();

  useEffect(() => {
    setState({ kind: "loading" });
    // Ask the server, not just the list from /me: the server runs all four checks for this company.
    api
      .myRolesIn(alias)
      .then(({ company }) => {
        rememberCompany(company.alias);
        setState({ kind: "ready", company });
        loadNumbers(company.alias).then(setNumbers).catch(() => undefined);
      })
      .catch((error) => {
        const message = error instanceof ApiError && error.status === 403 ? error.message : "Could not load this company.";
        setState({ kind: "denied", message });
      });
  }, [alias]);

  if (state.kind === "loading") {
    return (
      <div className="space-y-6">
        <Skeleton className="h-9 w-64" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {KPIS.map((kpi) => <Skeleton key={kpi.title} className="h-32" />)}
        </div>
      </div>
    );
  }

  if (state.kind === "denied") {
    return (
      <Card className="mx-auto max-w-md">
        <CardHeader className="items-center text-center">
          <AlertTriangle className="size-8 text-destructive" aria-hidden="true" />
          <CardTitle>No access</CardTitle>
          <CardDescription>{state.message}</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  const { company } = state;
  const firstName = (me.user.name ?? me.user.username).split(" ")[0];

  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";

  return (
    <div className="space-y-8">
      <section className="relative overflow-hidden rounded-2xl border bg-gradient-to-br from-primary/15 via-primary/5 to-transparent p-6 sm:p-8">
        <div className="pointer-events-none absolute -right-16 -top-16 size-64 rounded-full bg-primary/20 blur-3xl" aria-hidden="true" />
        <div className="relative flex flex-wrap items-end justify-between gap-6">
          <div className="space-y-2">
            <p className="text-sm text-muted-foreground">{greeting}, {firstName}</p>
            <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{company.name}</h1>
            <div className="flex flex-wrap gap-2">
              {company.roles.map((role) => (
                <Badge key={role} variant="secondary">{ROLE_LABELS[role] ?? role}</Badge>
              ))}
            </div>
          </div>
          <div className="flex flex-col items-start gap-2 sm:items-end">
            <p className="text-sm text-muted-foreground">
              {numbers.approvals ? `${numbers.approvals} agent action${numbers.approvals === 1 ? "" : "s"} waiting for approval` : "Your AI agents are up to date"}
            </p>
            <Button onClick={() => navigate(`/c/${company.alias}/agents`)}>
              <Bot aria-hidden="true" /> Open Agent Studio
            </Button>
          </div>
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPIS.map(({ key, title, hint, icon: Icon, chip }) => (
          <Card key={title} className="gap-2 transition hover:-translate-y-0.5 hover:shadow-md">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardDescription>{title}</CardDescription>
              <span className={`inline-flex size-8 items-center justify-center rounded-lg ${chip}`}>
                <Icon className="size-4" aria-hidden="true" />
              </span>
            </CardHeader>
            <CardContent>
              <p className="text-3xl font-semibold tabular-nums">{numbers[key] ?? "—"}</p>
              <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <section className="space-y-3">
        <div className="flex items-end justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">Your AI team</h2>
            <p className="text-sm text-muted-foreground">Specialist agents that work on {company.name}'s data and ask before they change anything.</p>
          </div>
        </div>
        <AgentTeam agents={agentsForRoles(company.roles)} counts={{
          collections: numbers.overdueInvoices !== undefined ? `${numbers.overdueInvoices} overdue invoice${numbers.overdueInvoices === 1 ? "" : "s"} to chase` : undefined,
          payables: numbers.exceptions !== undefined ? `${numbers.exceptions} invoice${numbers.exceptions === 1 ? "" : "s"} in exception` : undefined,
        }} />
      </section>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Needs attention</CardTitle>
            <CardDescription>What is waiting for someone in {company.name}.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1">
            {[
              { label: "Agent actions waiting for approval", count: numbers.approvals, path: "agents", icon: Bot },
              { label: "Supplier invoices in exception", count: numbers.exceptions, path: "matching", icon: ArrowLeftRight },
              { label: "Overdue customer invoices", count: numbers.overdueInvoices, path: "collections", icon: HandCoins },
              { label: "Open disputes", count: numbers.disputes === undefined ? undefined : Number(numbers.disputes), path: "disputes", icon: MessageSquareWarning },
            ].map(({ label, count, path, icon: Icon }) => (
              <button
                key={path}
                type="button"
                onClick={() => navigate(`/c/${company.alias}/${path}`)}
                className="flex w-full items-center gap-3 rounded-lg px-2 py-2 text-left text-sm hover:bg-muted"
              >
                <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
                <span className="flex-1">{label}</span>
                <Badge variant={count ? "default" : "secondary"}>{count ?? "—"}</Badge>
                <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
              </button>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Your access</CardTitle>
            <CardDescription>What your roles let you do in {company.name}.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {company.roles.map((role) => (
                <li key={role} className="space-y-0.5">
                  <p className="text-sm font-medium">{ROLE_LABELS[role] ?? role}</p>
                  <p className="text-sm text-muted-foreground">{ROLE_DESCRIPTIONS[role] ?? ""}</p>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
