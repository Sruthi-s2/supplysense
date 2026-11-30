import { Plus, Search, ShoppingCart } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type POStatus, type PurchaseOrderSummary } from "@/api";
import { StatusBadge, formatDate, formatMoney } from "@/components/purchasing/format";
import { SupplierStatusBadge } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

export const PURCHASING_ROLES = ["buyer", "owner", "admin"];

const VIEWS: Record<string, { label: string; statuses: POStatus[] | null }> = {
  all: { label: "All", statuses: null },
  drafts: { label: "Drafts", statuses: ["draft"] },
  approval: { label: "Waiting approval", statuses: ["pending_approval"] },
  open: { label: "Open", statuses: ["approved", "sent", "partially_received"] },
  closed: { label: "Closed", statuses: ["received", "cancelled"] },
};

export function PurchaseOrdersPage() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [orders, setOrders] = useState<PurchaseOrderSummary[] | null>(null);
  const [view, setView] = useState("all");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.purchaseOrders(alias).then(setOrders).catch((failure) => {
      setOrders([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load purchase orders.");
    });
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { statuses }]) =>
    [key, (orders ?? []).filter((o) => !statuses || statuses.includes(o.status)).length])), [orders]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    const statuses = VIEWS[view]!.statuses;
    return (orders ?? []).filter((o) => (!statuses || statuses.includes(o.status)) &&
      (!term || o.number.toLowerCase().includes(term) || o.supplier_name.toLowerCase().includes(term)));
  }, [orders, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const canCreate = company.canManage(...PURCHASING_ROLES);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Purchase orders</h1>
          <p className="text-muted-foreground">What {company.company.name} orders from its suppliers.</p>
        </div>
        {canCreate && (
          <Button onClick={() => navigate(`/c/${alias}/purchase-orders/new`)}><Plus aria-hidden="true" /> New purchase order</Button>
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
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search number or supplier"
                 className="w-64 pl-8" aria-label="Search purchase orders" />
        </div>
      </div>

      <Card className="py-0">
        {orders === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <ShoppingCart className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{orders.length === 0 ? "No purchase orders yet" : "No purchase orders match"}</p>
            <p className="text-sm">{orders.length === 0 ? "Create one to order from a supplier." : "Try another search or tab."}</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>Supplier</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Ordered</TableHead>
                <TableHead>Expected</TableHead>
                <TableHead className="pr-4 text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((order) => (
                <TableRow key={order.id} className="cursor-pointer"
                          onClick={() => navigate(`/c/${alias}/purchase-orders/${order.id}`)}>
                  <TableCell className="pl-4 font-medium">
                    {/* a real link too, so keyboard and screen-reader users can open it */}
                    <a href={`/c/${alias}/purchase-orders/${order.id}`} className="hover:underline"
                       onClick={(e) => { e.preventDefault(); navigate(`/c/${alias}/purchase-orders/${order.id}`); }}>
                      {order.number}
                    </a>
                  </TableCell>
                  <TableCell>{order.supplier_name}</TableCell>
                  <TableCell>
                    <span className="flex flex-wrap gap-1">
                      <StatusBadge status={order.status} />
                      {order.supplier_status && order.status === "sent" && <SupplierStatusBadge status={order.supplier_status} />}
                    </span>
                  </TableCell>
                  <TableCell className="tabular-nums">{formatDate(order.order_date)}</TableCell>
                  <TableCell className="tabular-nums">{formatDate(order.expected_date)}</TableCell>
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
