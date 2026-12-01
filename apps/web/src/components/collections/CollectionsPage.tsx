import { BellRing, HandCoins, Link2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type Receivables } from "@/api";
import { AR_ROLES, BUCKETS, STAGES } from "@/components/collections/format";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

export function CollectionsPage() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [data, setData] = useState<Receivables | null>(null);
  const [running, setRunning] = useState(false);
  const [riskFirst, setRiskFirst] = useState(false);
  const rows = useMemo(() => {
    const invoices = [...(data?.invoices ?? [])];
    return riskFirst ? invoices.sort((a, b) => (b.late_risk ?? -1) - (a.late_risk ?? -1)) : invoices;
  }, [data, riskFirst]);

  const load = useCallback(() => {
    api.receivables(alias).then(setData).catch((failure) => {
      toast.error(failure instanceof ApiError ? failure.message : "Could not load collections.");
    });
  }, [alias]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const canRun = company.canManage(...AR_ROLES);

  async function runReminders() {
    setRunning(true);
    try {
      const result = await api.runReminders(alias);
      if (result.sent.length === 0) toast.success("No reminders are due today");
      else {
        const emailed = result.sent.filter((r) => r.delivery === "email").length;
        toast.success(`${result.sent.length} reminder(s) sent`, {
          description: `${emailed} by email${emailed < result.sent.length ? `, ${result.sent.length - emailed} recorded only (no email address)` : ""}.`,
        });
      }
      load();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not send reminders.");
    } finally {
      setRunning(false);
    }
  }

  const currency = data?.invoices[0]?.currency ?? "USD";
  const total = Number(data?.total_outstanding ?? 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Collections</h1>
          <p className="max-w-3xl text-muted-foreground">
            What customers still owe {company.company.name}. Reminders go out 3 days before the due date, on it, and 7, 14 and 30
            days after — each one once, and a run never sends a pile of missed ones.
          </p>
        </div>
        {canRun && (
          <Button disabled={running} onClick={runReminders}><BellRing aria-hidden="true" /> {running ? "Sending…" : "Send due reminders"}</Button>
        )}
      </div>

      {data === null ? <Skeleton className="h-40" /> : (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Card className="py-4"><CardContent className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground uppercase">Outstanding</p>
              <p className="text-2xl font-semibold tabular-nums">{formatMoney(data.total_outstanding, currency)}</p>
            </CardContent></Card>
            <Card className="py-4"><CardContent className="space-y-1">
              <p className="text-xs font-medium text-muted-foreground uppercase">Overdue</p>
              <p className={cn("text-2xl font-semibold tabular-nums", Number(data.overdue_outstanding) > 0 && "text-red-700 dark:text-red-400")}>
                {formatMoney(data.overdue_outstanding, currency)}
              </p>
            </CardContent></Card>
          </div>

          <Card className="py-4">
            <CardContent className="space-y-3">
              <p className="text-xs font-medium text-muted-foreground uppercase">Aging</p>
              <div className="flex h-3 overflow-hidden rounded-full bg-muted" role="img" aria-label="Outstanding amount by how late it is">
                {total > 0 && BUCKETS.map((b) => (
                  <div key={b.key} className={b.className} style={{ width: `${(Number(data.buckets[b.key]) / total) * 100}%` }} />
                ))}
              </div>
              <ul className="grid gap-2 text-sm sm:grid-cols-5">
                {BUCKETS.map((b) => (
                  <li key={b.key} className="flex items-center gap-2">
                    <span className={cn("size-2.5 rounded-full", b.className)} aria-hidden="true" />
                    <span className="text-muted-foreground">{b.label}</span>
                    <span className="ml-auto font-medium tabular-nums sm:ml-0">{formatMoney(data.buckets[b.key], currency)}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          {data.risk_model && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
              <p>
                <span className="font-medium text-foreground">Late risk</span> is predicted from {company.company.name}'s own customers'
                payment history (model trained {formatDate(data.risk_model.trained_at)} on {data.risk_model.trained_on} invoices). It is
                a guide for who to chase first; nothing happens automatically.
              </p>
              <Button variant="outline" size="sm" onClick={() => setRiskFirst((value) => !value)}>
                {riskFirst ? "Sort by due date" : "Highest risk first"}
              </Button>
            </div>
          )}

          <Card className="py-0">
            {data.invoices.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
                <HandCoins className="size-10 opacity-60" aria-hidden="true" />
                <p className="font-medium text-foreground">Nothing outstanding</p>
                <p className="text-sm">Every issued invoice is paid.</p>
              </div>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-4">Invoice</TableHead>
                    <TableHead>Customer</TableHead>
                    <TableHead>Due</TableHead>
                    <TableHead>Late</TableHead>
                    <TableHead>Last reminder</TableHead>
                    <TableHead>Next reminder</TableHead>
                    {data.risk_model && <TableHead>Late risk</TableHead>}
                    <TableHead className="pr-4 text-right">Outstanding</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.map((row) => {
                    const open = () => navigate(`/c/${alias}/customer-invoices/${row.invoice_id}`);
                    return (
                      <TableRow key={row.invoice_id} className="cursor-pointer" onClick={open}>
                        <TableCell className="pl-4 font-medium">
                          <a href={`/c/${alias}/customer-invoices/${row.invoice_id}`} className="hover:underline"
                             onClick={(e) => { e.preventDefault(); open(); }}>{row.number}</a>
                        </TableCell>
                        <TableCell>
                          <span className="inline-flex items-center gap-1.5">
                            {row.customer_name}
                            {row.connected && <Link2 className="size-3.5 text-muted-foreground" aria-label="Connected customer" />}
                          </span>
                        </TableCell>
                        <TableCell className="tabular-nums">{formatDate(row.due_date)}</TableCell>
                        <TableCell className={cn("tabular-nums", row.days_overdue > 0 && "font-medium text-red-700 dark:text-red-400")}>
                          {row.days_overdue > 0 ? `${row.days_overdue} days` : row.days_overdue === 0 ? "Due today" : `in ${-row.days_overdue} days`}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {row.last_reminder_stage ? `${STAGES[row.last_reminder_stage]} · ${formatDate(row.last_reminder_at)}` : "—"}
                        </TableCell>
                        <TableCell className="text-muted-foreground">
                          {row.next_stage ? `${STAGES[row.next_stage]} · ${formatDate(row.next_reminder_on)}` : "—"}
                        </TableCell>
                        {data.risk_model && <TableCell><RiskBadge risk={row.late_risk} reason={row.late_risk_reason} /></TableCell>}
                        <TableCell className="pr-4 text-right tabular-nums">{formatMoney(row.outstanding, row.currency)}</TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

// Advisory label for the ML prediction; the reason is shown under it so nobody has to trust a bare number.
function RiskBadge({ risk, reason }: { risk: number | null; reason: string | null }) {
  if (risk === null) return <span className="text-muted-foreground">—</span>;
  const [label, className] = risk >= 0.6 ? ["High", "border-red-600/30 bg-red-500/10 text-red-700 dark:text-red-400"]
    : risk >= 0.3 ? ["Medium", "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400"]
    : ["Low", "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"];
  return (
    <div className="space-y-0.5">
      <Badge variant="outline" className={className}>{label} · {Math.round(risk * 100)}%</Badge>
      {reason && <p className="max-w-56 text-xs whitespace-normal text-muted-foreground">{reason}</p>}
    </div>
  );
}
