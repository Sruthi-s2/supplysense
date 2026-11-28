import { AlertTriangle, Clock, FileText, Inbox, MessageSquareWarning, Wallet } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams } from "react-router";

import { ApiError, ROLE_LABELS, api, rememberCompany, type Company, type Me, type Role } from "@/api";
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
  sales: "Quotes and sales orders",
  viewer: "Read-only access",
};

// Shown with "—" until the modules that produce these numbers are built.
const KPIS = [
  { title: "Receivables", hint: "Open customer invoices", icon: Wallet },
  { title: "Payables", hint: "Open supplier invoices", icon: FileText },
  { title: "Overdue", hint: "Past their due date", icon: Clock },
  { title: "Open disputes", hint: "Waiting for a decision", icon: MessageSquareWarning },
];

export function CompanyHome({ me }: { me: Me }) {
  const { alias = "" } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    setState({ kind: "loading" });
    // Ask the server, not just the list from /me: the server runs all four checks for this company.
    api
      .myRolesIn(alias)
      .then(({ company }) => {
        rememberCompany(company.alias);
        setState({ kind: "ready", company });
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

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <p className="text-sm text-muted-foreground">Welcome back, {firstName}</p>
          <h1 className="text-3xl font-semibold tracking-tight">{company.name}</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          {company.roles.map((role) => (
            <Badge key={role} variant="secondary">{ROLE_LABELS[role] ?? role}</Badge>
          ))}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPIS.map(({ title, hint, icon: Icon }) => (
          <Card key={title} className="gap-2">
            <CardHeader className="flex flex-row items-center justify-between">
              <CardDescription>{title}</CardDescription>
              <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
            </CardHeader>
            <CardContent>
              <p className="text-3xl font-semibold tabular-nums">—</p>
              <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Needs attention</CardTitle>
            <CardDescription>Invoices that don't match, disputes and late payments will be listed here.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col items-center justify-center gap-2 py-10 text-center text-muted-foreground">
            <Inbox className="size-10 opacity-60" aria-hidden="true" />
            <p className="text-sm">Nothing yet. Orders and invoices arrive with the Purchasing and Sales modules.</p>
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
