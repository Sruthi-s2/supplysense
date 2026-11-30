import { Link2, Package, Plus, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type SOStatus, type SalesOrderSummary } from "@/api";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { OrderStatusBadge, SALES_ROLES } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

const VIEWS: Record<string, { label: string; statuses: SOStatus[] | null }> = {
  all: { label: "All", statuses: null },
  new: { label: "New", statuses: ["new"] },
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

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.salesOrders(alias).then(setOrders).catch((failure) => {
      setOrders([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load sales orders.");
    });
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { statuses }]) =>
    [key, (orders ?? []).filter((o) => !statuses || statuses.includes(o.status)).length])), [orders]);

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
            What customers order from {company.company.name}. Orders from connected customers arrive here by themselves.
          </p>
        </div>
        {canCreate && (
          <Button onClick={() => navigate(`/c/${alias}/sales-orders/new`)}><Plus aria-hidden="true" /> New sales order</Button>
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
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <Package className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{orders.length === 0 ? "No sales orders yet" : "No sales orders match"}</p>
            <p className="text-sm">{orders.length === 0 ? "Connected customers' purchase orders will appear here." : "Try another search or tab."}</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>Customer</TableHead>
                <TableHead>Their reference</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Ordered</TableHead>
                <TableHead>Wanted by</TableHead>
                <TableHead className="pr-4 text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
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
