import { ArrowLeft, Ban, Check, Pencil, Send, Truck, Undo2, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type POAction, type POStatus, type PurchaseOrder } from "@/api";
import { PURCHASING_ROLES } from "@/components/purchasing/PurchaseOrdersPage";
import { ReceiveDialog } from "@/components/purchasing/ReceiveDialog";
import { StatusBadge, formatDate, formatMoney, formatQuantity } from "@/components/purchasing/format";
import { SupplierStatusBadge } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

const DONE: Record<string, string> = {
  submit: "Submitted", approve: "Approved", reject: "Sent back to draft", send: "Marked as sent", cancel: "Cancelled",
};

// The four steps a purchase order goes through, for the progress strip at the top.
const STEPS: { label: string; reached: POStatus[] }[] = [
  { label: "Draft", reached: ["draft", "pending_approval", "approved", "sent", "partially_received", "received"] },
  { label: "Approved", reached: ["approved", "sent", "partially_received", "received"] },
  { label: "Sent", reached: ["sent", "partially_received", "received"] },
  { label: "Received", reached: ["received"] },
];

export function PurchaseOrderDetail() {
  const { alias = "", id = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [order, setOrder] = useState<PurchaseOrder | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState<POAction | null>(null);
  const [receiving, setReceiving] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const load = useCallback(async () => {
    try {
      setOrder(await api.purchaseOrder(alias, id));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) setMissing(true);
      else toast.error(failure instanceof ApiError ? failure.message : "Could not load the purchase order.");
    }
  }, [alias, id]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (missing) return <p className="text-muted-foreground">This purchase order does not exist, or belongs to another company.</p>;
  if (company.kind === "loading" || order === null) return <Skeleton className="h-96" />;

  const canBuy = company.canManage(...PURCHASING_ROLES);
  const canApprove = company.canManage("owner", "admin");
  const nothingReceived = order.lines.every((line) => Number(line.received_quantity) === 0);
  const overLimit = Number(order.total) > Number(order.approval_limit);

  async function act(action: POAction) {
    setBusy(action);
    try {
      const updated = await api.purchaseOrderAction(alias, id, action);
      setOrder(updated);
      const extra = action === "submit" && updated.status === "pending_approval" ? " — waiting for an owner or admin to approve" : "";
      toast.success(`${DONE[action]}${extra}`);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(null);
      setConfirmCancel(false);
    }
  }

  const lineName = (lineId: string) => order.lines.find((line) => line.id === lineId);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <Button variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(`/c/${alias}/purchase-orders`)}>
          <ArrowLeft aria-hidden="true" /> Purchase orders
        </Button>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">{order.number}</h1>
            <StatusBadge status={order.status} />
            {order.supplier_status && <SupplierStatusBadge status={order.supplier_status} />}
          </div>
          <div className="flex flex-wrap gap-2">
            {canBuy && order.status === "draft" && (
              <>
                <Button variant="outline" onClick={() => navigate(`/c/${alias}/purchase-orders/${id}/edit`)}><Pencil aria-hidden="true" /> Edit</Button>
                <Button disabled={busy !== null} onClick={() => act("submit")}><Upload aria-hidden="true" /> Submit</Button>
              </>
            )}
            {canApprove && order.status === "pending_approval" && (
              <>
                <Button variant="outline" disabled={busy !== null} onClick={() => act("reject")}><Undo2 aria-hidden="true" /> Send back</Button>
                <Button disabled={busy !== null} onClick={() => act("approve")}><Check aria-hidden="true" /> Approve</Button>
              </>
            )}
            {canBuy && order.status === "approved" && (
              <Button disabled={busy !== null} onClick={() => act("send")}><Send aria-hidden="true" /> Mark as sent</Button>
            )}
            {canBuy && (order.status === "sent" || order.status === "partially_received") && (
              <Button onClick={() => setReceiving(true)}><Truck aria-hidden="true" /> Record delivery</Button>
            )}
            {canBuy && ["draft", "pending_approval", "approved", "sent"].includes(order.status) && nothingReceived && (
              <Button variant="ghost" className="text-destructive" disabled={busy !== null} onClick={() => setConfirmCancel(true)}>
                <Ban aria-hidden="true" /> Cancel order
              </Button>
            )}
          </div>
        </div>
      </div>

      {order.status !== "cancelled" && (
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

      {order.supplier_status === "rejected" && order.status === "sent" && (
        <Card className="border-red-600/30 bg-red-500/5">
          <CardContent className="text-sm">
            {order.supplier_name} rejected this order. Cancel it and order elsewhere, or contact them.
          </CardContent>
        </Card>
      )}
      {order.supplier_status === "shipped" && order.status === "sent" && (
        <p className="text-sm text-muted-foreground">
          {order.supplier_name} has shipped it. Record the delivery when it arrives — you pay for what you receive.
        </p>
      )}

      {order.status === "pending_approval" && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="text-sm">
            The total {formatMoney(order.total, order.currency)} is above the {formatMoney(order.approval_limit, order.currency)} approval
            limit, so an owner or admin must approve it before it can be sent.
          </CardContent>
        </Card>
      )}
      {order.status === "draft" && canBuy && overLimit && !canApprove && (
        <p className="text-sm text-muted-foreground">
          Above {formatMoney(order.approval_limit, order.currency)}: after you submit, an owner or admin needs to approve it.
        </p>
      )}

      <Card>
        <CardContent className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Supplier" value={order.supplier_name} />
          <Fact label="Ordered on" value={formatDate(order.order_date)} />
          <Fact label="Expected" value={formatDate(order.expected_date)} />
          <Fact label="Total" value={formatMoney(order.total, order.currency)} />
          {order.approved_at && <Fact label="Approved on" value={formatDate(order.approved_at)} />}
          {order.sent_at && <Fact label="Sent on" value={formatDate(order.sent_at)} />}
          {order.supplier_status_at && <Fact label="Supplier updated" value={formatDate(order.supplier_status_at)} />}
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
              <TableHead className="text-right">Ordered</TableHead>
              <TableHead className="text-right">Received</TableHead>
              <TableHead className="text-right">Unit price</TableHead>
              <TableHead className="pr-4 text-right">Amount</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {order.lines.length === 0 && (
              <TableRow><TableCell colSpan={6} className="py-8 text-center text-muted-foreground">No lines yet. Edit the draft to add some.</TableCell></TableRow>
            )}
            {order.lines.map((line) => {
              const full = Number(line.received_quantity) >= Number(line.quantity);
              return (
                <TableRow key={line.id}>
                  <TableCell className="pl-4 text-muted-foreground">{line.line_no}</TableCell>
                  <TableCell className="font-medium">{line.description}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)} {line.unit}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", full ? "text-emerald-700 dark:text-emerald-400" : "text-muted-foreground")}>
                    {formatQuantity(line.received_quantity)} {line.unit}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatMoney(line.unit_price, order.currency)}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{formatMoney(line.amount, order.currency)}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableCell colSpan={5} className="pl-4 text-right">Total</TableCell>
              <TableCell className="pr-4 text-right tabular-nums">{formatMoney(order.total, order.currency)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </Card>

      {order.receipts.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Deliveries</CardTitle>
            <CardDescription>Goods receipts recorded against this order.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {order.receipts.map((receipt) => (
              <div key={receipt.id} className="rounded-md border p-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <p className="font-medium">{receipt.number}</p>
                  <p className="text-sm text-muted-foreground">Received {formatDate(receipt.received_date)}</p>
                </div>
                <ul className="mt-2 space-y-0.5 text-sm">
                  {receipt.lines.map((line) => {
                    const poLine = lineName(line.purchase_order_line_id);
                    return (
                      <li key={line.purchase_order_line_id}>
                        {formatQuantity(line.quantity)} {poLine?.unit} · {poLine?.description}
                      </li>
                    );
                  })}
                </ul>
                {receipt.notes && <p className="mt-2 text-sm text-muted-foreground">{receipt.notes}</p>}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <ReceiveDialog alias={alias} order={order} open={receiving} onOpenChange={setReceiving} onReceived={setOrder} />

      <Dialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Cancel {order.number}?</DialogTitle>
            <DialogDescription>
              {order.status === "sent" && order.supplier_status
                ? `${order.supplier_name}'s copy of the order is cancelled too. `
                : order.status === "sent" ? `Tell ${order.supplier_name} too: they already have this order. ` : ""}
              A cancelled order cannot be reopened.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmCancel(false)}>Keep it</Button>
            <Button variant="destructive" disabled={busy !== null} onClick={() => act("cancel")}>Cancel order</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-foreground uppercase">{label}</p>
      <p className="whitespace-pre-line">{value}</p>
    </div>
  );
}
