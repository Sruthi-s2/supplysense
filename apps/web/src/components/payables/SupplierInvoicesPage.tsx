import { ArrowLeftRight, FileText, Link2, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type SIStatus, type SupplierInvoiceSummary } from "@/api";
import { AP_ROLES, SIStatusBadge } from "@/components/payables/format";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

const VIEWS: Record<string, { label: string; statuses: SIStatus[] | null }> = {
  all: { label: "All", statuses: null },
  exception: { label: "Exceptions", statuses: ["exception"] },
  to_approve: { label: "To approve", statuses: ["matched", "exception"] },
  to_pay: { label: "To pay", statuses: ["approved"] },
  closed: { label: "Closed", statuses: ["paid", "rejected", "cancelled"] },
};

// "Supplier invoices" shows everything; "Matching" opens on the exceptions that need a person.
export function SupplierInvoicesPage({ mode = "invoices" }: { mode?: "invoices" | "matching" }) {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [invoices, setInvoices] = useState<SupplierInvoiceSummary[] | null>(null);
  const [view, setView] = useState(mode === "matching" ? "exception" : "all");
  const [search, setSearch] = useState("");

  useEffect(() => setView(mode === "matching" ? "exception" : "all"), [mode]);

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.supplierInvoices(alias).then(setInvoices).catch((failure) => {
      setInvoices([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load supplier invoices.");
    });
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { statuses }]) =>
    [key, (invoices ?? []).filter((i) => !statuses || statuses.includes(i.status)).length])), [invoices]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    const statuses = VIEWS[view]!.statuses;
    return (invoices ?? []).filter((i) => (!statuses || statuses.includes(i.status)) && (!term ||
      [i.number, i.supplier_invoice_number, i.supplier_name, i.purchase_order_number]
        .some((value) => value.toLowerCase().includes(term))));
  }, [invoices, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const canEnter = company.canManage(...AP_ROLES);
  const open = (id: string) => navigate(`/c/${alias}/supplier-invoices/${id}`);
  const matching = mode === "matching";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">{matching ? "Matching" : "Supplier invoices"}</h1>
          <p className="max-w-3xl text-muted-foreground">
            {matching
              ? "Each bill is checked against its purchase order and what actually arrived. Exceptions need a person to decide."
              : `Bills ${company.company.name} received. Connected suppliers' invoices arrive by themselves; others are typed in.`}
          </p>
        </div>
        {canEnter && !matching && (
          <Button onClick={() => navigate(`/c/${alias}/supplier-invoices/new`)}><Plus aria-hidden="true" /> Enter invoice</Button>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={view} onValueChange={setView}>
          <TabsList>
            {Object.entries(VIEWS).map(([key, { label }]) => (
              <TabsTrigger key={key} value={key}>{label} ({counts[key] ?? 0})</TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search invoice, supplier or PO"
                 className="w-72 pl-8" aria-label="Search supplier invoices" />
        </div>
      </div>

      <Card className="py-0">
        {invoices === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            {matching ? <ArrowLeftRight className="size-10 opacity-60" aria-hidden="true" /> : <FileText className="size-10 opacity-60" aria-hidden="true" />}
            <p className="font-medium text-foreground">
              {invoices.length === 0 ? "No supplier invoices yet" : matching && view === "exception" ? "No exceptions — everything matches" : "No invoices match"}
            </p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>Supplier</TableHead>
                <TableHead>Their invoice</TableHead>
                <TableHead>PO</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Due</TableHead>
                <TableHead className="text-right">Billed</TableHead>
                <TableHead className="pr-4 text-right">Payable</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((invoice) => {
                const short = Number(invoice.payable_total) < Number(invoice.invoice_total);
                return (
                  <TableRow key={invoice.id} className="cursor-pointer" onClick={() => open(invoice.id)}>
                    <TableCell className="pl-4 font-medium">
                      <a href={`/c/${alias}/supplier-invoices/${invoice.id}`} className="hover:underline"
                         onClick={(e) => { e.preventDefault(); open(invoice.id); }}>
                        {invoice.number}
                      </a>
                    </TableCell>
                    <TableCell>
                      <span className="inline-flex items-center gap-1.5">
                        {invoice.supplier_name}
                        {invoice.connected && <Link2 className="size-3.5 text-muted-foreground" aria-label="Connected supplier" />}
                      </span>
                    </TableCell>
                    <TableCell className="text-muted-foreground">{invoice.supplier_invoice_number}</TableCell>
                    <TableCell className="text-muted-foreground">{invoice.purchase_order_number}</TableCell>
                    <TableCell><SIStatusBadge status={invoice.status} /></TableCell>
                    <TableCell className="tabular-nums">{formatDate(invoice.due_date)}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMoney(invoice.invoice_total, invoice.currency)}</TableCell>
                    <TableCell className={cn("pr-4 text-right tabular-nums", short && "font-medium text-amber-700 dark:text-amber-400")}>
                      {formatMoney(invoice.payable_total, invoice.currency)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
