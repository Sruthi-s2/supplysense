import { ArrowLeft, Ban, Check, FileText, Link2, Truck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type SOAction, type SOStatus, type SalesOrder } from "@/api";
import { formatDate, formatMoney, formatQuantity } from "@/components/purchasing/format";
import { Fact, INVOICE_ROLES, InvoiceStatusBadge, OrderStatusBadge, SALES_ROLES } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

const DONE: Record<SOAction, string> = { accept: "Accepted", ship: "Marked as shipped", cancel: "Cancelled" };

const STEPS: { label: string; reached: SOStatus[] }[] = [
  { label: "Received", reached: ["new", "accepted", "shipped", "invoiced"] },
  { label: "Accepted", reached: ["accepted", "shipped", "invoiced"] },
  { label: "Shipped", reached: ["shipped", "invoiced"] },
  { label: "Invoiced", reached: ["invoiced"] },
];

const CAME_IN: Record<string, string> = {
  supplysense: "From their SupplySense PO",
  api: "From their system (partner API)",
  email: "By email (Document inbox)",
  manual: "Typed in by sales",
};

export function SalesOrderDetail() {
  const { alias = "", id = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [order, setOrder] = useState<SalesOrder | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<"reject" | "cancel" | null>(null);
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    try {
      setOrder(await api.salesOrder(alias, id));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) setMissing(true);
      else toast.error(failure instanceof ApiError ? failure.message : "Could not load the sales order.");
    }
  }, [alias, id]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (missing) return <p className="text-muted-foreground">This sales order does not exist, or belongs to another company.</p>;
  if (company.kind === "loading" || order === null) return <Skeleton className="h-96" />;

  const canSell = company.canManage(...SALES_ROLES);
  const canInvoice = company.canManage(...INVOICE_ROLES);
  const openInvoice = order.invoices.find((invoice) => invoice.status !== "cancelled");

  async function run(work: () => Promise<void>) {
    setBusy(true);
    try {
      await work();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
      setDialog(null);
    }
  }

  const act = (action: SOAction) => run(async () => {
    setOrder(await api.salesOrderAction(alias, id, action));
    toast.success(DONE[action]);
  });
  const reject = () => run(async () => {
    setOrder(await api.rejectSalesOrder(alias, id, reason.trim()));
    toast.success("Rejected — the customer can see your reason");
  });
  const invoice = () => run(async () => {
    const created = await api.createInvoice(alias, id);
    toast.success(`${created.number} drafted`);
    navigate(`/c/${alias}/customer-invoices/${created.id}`);
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <Button variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(`/c/${alias}/sales-orders`)}>
          <ArrowLeft aria-hidden="true" /> Sales orders
        </Button>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">{order.number}</h1>
            <OrderStatusBadge status={order.status} />
          </div>
          <div className="flex flex-wrap gap-2">
            {canSell && order.status === "new" && (
              <>
                <Button variant="outline" disabled={busy} onClick={() => { setReason(""); setDialog("reject"); }}>
                  <X aria-hidden="true" /> Reject
                </Button>
                <Button disabled={busy} onClick={() => act("accept")}><Check aria-hidden="true" /> Accept</Button>
              </>
            )}
            {canSell && order.status === "accepted" && (
              <Button disabled={busy} onClick={() => act("ship")}><Truck aria-hidden="true" /> Mark as shipped</Button>
            )}
            {canInvoice && order.status === "shipped" && !openInvoice && (
              <Button disabled={busy} onClick={invoice}><FileText aria-hidden="true" /> Create invoice</Button>
            )}
            {canSell && (order.status === "new" || order.status === "accepted") && (
              <Button variant="ghost" className="text-destructive" disabled={busy} onClick={() => setDialog("cancel")}>
                <Ban aria-hidden="true" /> Cancel order
              </Button>
            )}
          </div>
        </div>
      </div>

      {!["rejected", "cancelled"].includes(order.status) && (
        <ol className="grid grid-cols-4 gap-2" aria-label="Progress">
          {STEPS.map((step) => {
            const reached = step.reached.includes(order.status);
            return (
              <li key={step.label} className="space-y-1.5">
                <div className={cn("h-1.5 rounded-full", reached ? "bg-primary" : "bg-muted")} />
                <p className={cn("text-xs", reached ? "font-medium" : "text-muted-foreground")}>{step.label}</p>
              </li>
            );
          })}
        </ol>
      )}

      {order.connected && order.status === "new" && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="flex gap-2 text-sm">
            <Link2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>
              {order.customer_name} sent this as purchase order {order.customer_reference} through SupplySense.
              Accept or reject it — they see your answer on their order straight away.
            </span>
          </CardContent>
        </Card>
      )}
      {order.channel === "api" && order.status === "new" && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="flex gap-2 text-sm">
            <Link2 className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <span>
              {order.customer_name} sent this as order {order.customer_reference} from their own system (partner API).
              Accept or reject it — their system can read your answer.
            </span>
          </CardContent>
        </Card>
      )}
      {order.status === "shipped" && order.connected && (
        <p className="text-sm text-muted-foreground">
          {order.customer_name} sees it as shipped. They record what actually arrives; their payment follows what they received.
        </p>
      )}
      {order.status === "rejected" && order.rejection_reason && (
        <Card className="border-red-600/30 bg-red-500/5">
          <CardContent className="text-sm"><span className="font-medium">Rejected:</span> {order.rejection_reason}</CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Customer" value={order.customer_name} />
          <Fact label="Their reference" value={order.customer_reference ?? "—"} />
          <Fact label="Ordered on" value={formatDate(order.order_date)} />
          <Fact label="Wanted by" value={formatDate(order.requested_date)} />
          <Fact label="Total" value={formatMoney(order.total, order.currency)} />
          <Fact label="Came in" value={CAME_IN[order.channel] ?? "Typed in by sales"} />
          {order.shipped_at && <Fact label="Shipped on" value={formatDate(order.shipped_at)} />}
          {order.cancelled_at && <Fact label="Cancelled on" value={formatDate(order.cancelled_at)} />}
          {order.notes && <div className="sm:col-span-2 lg:col-span-4"><Fact label="Notes" value={order.notes} /></div>}
        </CardContent>
      </Card>

      <Card className="py-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-10 pl-4">#</TableHead>
              <TableHead>Item</TableHead>
              <TableHead className="text-right">Quantity</TableHead>
              <TableHead className="text-right">Unit price</TableHead>
              <TableHead className="pr-4 text-right">Amount</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {order.lines.map((line) => (
              <TableRow key={line.id}>
                <TableCell className="pl-4 text-muted-foreground">{line.line_no}</TableCell>
                <TableCell className="font-medium">{line.description}</TableCell>
                <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)} {line.unit}</TableCell>
                <TableCell className="text-right tabular-nums">{formatMoney(line.unit_price, order.currency)}</TableCell>
                <TableCell className="pr-4 text-right tabular-nums">{formatMoney(line.amount, order.currency)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableCell colSpan={4} className="pl-4 text-right">Total</TableCell>
              <TableCell className="pr-4 text-right tabular-nums">{formatMoney(order.total, order.currency)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </Card>

      {order.invoices.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Invoices</CardTitle>
            <CardDescription>An order is billed once; a cancelled invoice can be replaced.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {order.invoices.map((inv) => (
              <button key={inv.id} type="button" onClick={() => navigate(`/c/${alias}/customer-invoices/${inv.id}`)}
                      className="flex w-full flex-wrap items-center justify-between gap-2 rounded-md border p-3 text-left hover:bg-muted/50">
                <span className="flex items-center gap-3"><span className="font-medium">{inv.number}</span><InvoiceStatusBadge status={inv.status} /></span>
                <span className="text-sm text-muted-foreground tabular-nums">
                  Due {formatDate(inv.due_date)} · {formatMoney(inv.total, inv.currency)}
                </span>
              </button>
            ))}
          </CardContent>
        </Card>
      )}

      <Dialog open={dialog === "reject"} onOpenChange={(open) => setDialog(open ? "reject" : null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Reject {order.number}?</DialogTitle>
            <DialogDescription>{order.customer_name} will see this reason on their purchase order.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="reject-reason">Reason</Label>
            <Textarea id="reject-reason" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)}
                      placeholder="Out of stock until January" />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialog(null)}>Keep it</Button>
            <Button variant="destructive" disabled={busy || !reason.trim()} onClick={reject}>Reject order</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={dialog === "cancel"} onOpenChange={(open) => setDialog(open ? "cancel" : null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Cancel {order.number}?</DialogTitle>
            <DialogDescription>
              {order.connected ? `${order.customer_name} will see it as cancelled on their purchase order. ` : ""}
              A cancelled order cannot be reopened.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialog(null)}>Keep it</Button>
            <Button variant="destructive" disabled={busy} onClick={() => act("cancel")}>Cancel order</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
