import { Inbox, Link2, Package, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, agentsApi, api, type IntakeItem, type SOStatus, type SalesOrderSummary } from "@/api";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { OrderStatusBadge, SALES_ROLES } from "@/components/sales/format";
import { SourceBadge } from "@/components/SourceBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

const VIEWS: Record<string, { label: string; statuses: SOStatus[] | null }> = {
  all: { label: "All", statuses: null },
  to_approve: { label: "To approve", statuses: ["new"] },  // from SupplySense or a partner's system; plus email drafts
  to_ship: { label: "To ship", statuses: ["accepted"] },
  to_invoice: { label: "To invoice", statuses: ["shipped"] },
  closed: { label: "Closed", statuses: ["invoiced", "rejected", "cancelled"] },
};

export function SalesOrdersPage() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [orders, setOrders] = useState<SalesOrderSummary[] | null>(null);
  const [view, setView] = useState("all");
  const [search, setSearch] = useState("");
  const [drafts, setDrafts] = useState<IntakeItem[]>([]);  // orders read from email, waiting in the Document inbox

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.salesOrders(alias).then(setOrders).catch((failure) => {
      setOrders([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load sales orders.");
    });
    // Best effort: people without the Document inbox simply see no drafts.
    agentsApi.inbox(alias)
      .then((inbox) => setDrafts(inbox.items.filter((i) => i.kind === "sales_order" && i.status === "pending")))
      .catch(() => setDrafts([]));
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { statuses }]) =>
    [key, (orders ?? []).filter((o) => !statuses || statuses.includes(o.status)).length
      + (key === "to_approve" ? drafts.length : 0)])), [orders, drafts]);
  const showDrafts = view === "to_approve" && drafts.length > 0;

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    const statuses = VIEWS[view]!.statuses;
    return (orders ?? []).filter((o) => (!statuses || statuses.includes(o.status)) && (!term ||
      [o.number, o.customer_name, o.customer_reference ?? ""].some((text) => text.toLowerCase().includes(term))));
  }, [orders, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const canCreate = company.canManage(...SALES_ROLES);
  const open = (id: string) => navigate(`/c/${alias}/sales-orders/${id}`);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Sales orders</h1>
          <p className="text-muted-foreground">
            Every order {company.company.name} receives, in one place: from customers on SupplySense, from their own
            systems (partner API) and by email. Each one waits in To approve until someone accepts it.
          </p>
        </div>
        {canCreate && (
          <Button variant="outline" onClick={() => navigate(`/c/${alias}/sales-orders/new`)}>
            <Plus aria-hidden="true" /> Add manually
          </Button>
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
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search number, customer or reference"
                 className="w-72 pl-8" aria-label="Search sales orders" />
        </div>
      </div>

      <Card className="py-0">
        {orders === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 && !showDrafts ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <Package className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{orders.length === 0 ? "No sales orders yet" : "No sales orders match"}</p>
            <p className="text-sm">{orders.length === 0 ? "Orders from SupplySense, partner systems and email will appear here." : "Try another search or tab."}</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>Customer</TableHead>
                <TableHead>Their reference</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Source</TableHead>
                <TableHead>Ordered</TableHead>
                <TableHead>Wanted by</TableHead>
                <TableHead className="pr-4 text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {showDrafts && drafts.map((draft) => (
                <TableRow key={draft.id} className="cursor-pointer" onClick={() => navigate(`/c/${alias}/inbox`)}>
                  <TableCell className="pl-4 text-muted-foreground">
                    <a href={`/c/${alias}/inbox`} className="hover:underline" onClick={(e) => { e.preventDefault(); navigate(`/c/${alias}/inbox`); }}>
                      Draft
                    </a>
                  </TableCell>
                  <TableCell>{draft.draft?.partner_name ?? draft.sender ?? "Unknown sender"}</TableCell>
                  <TableCell className="text-muted-foreground">{draft.draft?.reference ?? "—"}</TableCell>
                  <TableCell><Badge variant="outline" className="border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400">
                    <Inbox aria-hidden="true" /> Check in Document inbox</Badge></TableCell>
                  <TableCell><SourceBadge channel="email" /></TableCell>
                  <TableCell className="tabular-nums">{formatDate(draft.created_at.slice(0, 10))}</TableCell>
                  <TableCell className="tabular-nums">{formatDate(draft.draft?.requested_date ?? null)}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{draft.draft?.total ? formatMoney(draft.draft.total, "USD") : "—"}</TableCell>
                </TableRow>
              ))}
              {visible.map((order) => (
                <TableRow key={order.id} className="cursor-pointer" onClick={() => open(order.id)}>
                  <TableCell className="pl-4 font-medium">
                    <a href={`/c/${alias}/sales-orders/${order.id}`} className="hover:underline"
                       onClick={(e) => { e.preventDefault(); open(order.id); }}>
                      {order.number}
                    </a>
                  </TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1.5">
                      {order.customer_name}
                      {order.connected && <Link2 className="size-3.5 text-muted-foreground" aria-label="Connected customer" />}
                    </span>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{order.customer_reference ?? "—"}</TableCell>
                  <TableCell><OrderStatusBadge status={order.status} /></TableCell>
                  <TableCell><SourceBadge channel={order.channel} /></TableCell>
                  <TableCell className="tabular-nums">{formatDate(order.order_date)}</TableCell>
                  <TableCell className="tabular-nums">{formatDate(order.requested_date)}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{formatMoney(order.total, order.currency)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
