import { FileText, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type InvoiceStatus, type InvoiceSummary } from "@/api";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { InvoiceStatusBadge } from "@/components/sales/format";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

const VIEWS: Record<string, { label: string; statuses: InvoiceStatus[] | null }> = {
  all: { label: "All", statuses: null },
  draft: { label: "Drafts", statuses: ["draft"] },
  issued: { label: "Issued", statuses: ["issued"] },
  cancelled: { label: "Cancelled", statuses: ["cancelled"] },
};

export function CustomerInvoicesPage() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [invoices, setInvoices] = useState<InvoiceSummary[] | null>(null);
  const [view, setView] = useState("all");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.customerInvoices(alias).then(setInvoices).catch((failure) => {
      setInvoices([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load invoices.");
    });
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { statuses }]) =>
    [key, (invoices ?? []).filter((i) => !statuses || statuses.includes(i.status)).length])), [invoices]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    const statuses = VIEWS[view]!.statuses;
    return (invoices ?? []).filter((i) => (!statuses || statuses.includes(i.status)) && (!term ||
      [i.number, i.customer_name, i.customer_reference ?? ""].some((text) => text.toLowerCase().includes(term))));
  }, [invoices, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const open = (id: string) => navigate(`/c/${alias}/customer-invoices/${id}`);
  const today = new Date().toISOString().slice(0, 10);

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-3xl font-semibold tracking-tight">Customer invoices</h1>
        <p className="text-muted-foreground">Bills {company.company.name} sends for shipped orders. Create one from a shipped sales order.</p>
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
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search number, customer or reference"
                 className="w-72 pl-8" aria-label="Search invoices" />
        </div>
      </div>

      <Card className="py-0">
        {invoices === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <FileText className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{invoices.length === 0 ? "No invoices yet" : "No invoices match"}</p>
            <p className="text-sm">{invoices.length === 0 ? "Ship a sales order, then invoice it from the order's page." : "Try another search or tab."}</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>Customer</TableHead>
                <TableHead>Their reference</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Invoice date</TableHead>
                <TableHead>Due</TableHead>
                <TableHead className="pr-4 text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((invoice) => {
                const overdue = invoice.status === "issued" && invoice.due_date < today;
                return (
                  <TableRow key={invoice.id} className="cursor-pointer" onClick={() => open(invoice.id)}>
                    <TableCell className="pl-4 font-medium">
                      <a href={`/c/${alias}/customer-invoices/${invoice.id}`} className="hover:underline"
                         onClick={(e) => { e.preventDefault(); open(invoice.id); }}>
                        {invoice.number}
                      </a>
                    </TableCell>
                    <TableCell>{invoice.customer_name}</TableCell>
                    <TableCell className="text-muted-foreground">{invoice.customer_reference ?? "—"}</TableCell>
                    <TableCell><InvoiceStatusBadge status={invoice.status} /></TableCell>
                    <TableCell className="tabular-nums">{formatDate(invoice.invoice_date)}</TableCell>
                    <TableCell className={overdue ? "font-medium text-destructive tabular-nums" : "tabular-nums"}>
                      {formatDate(invoice.due_date)}{overdue && " · overdue"}
                    </TableCell>
                    <TableCell className="pr-4 text-right tabular-nums">{formatMoney(invoice.total, invoice.currency)}</TableCell>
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
