import { ArrowLeft, Banknote, Link2, MessageSquareWarning, RefreshCw, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type SIAction, type SupplierInvoice } from "@/api";
import { RaiseDisputeDialog } from "@/components/disputes/RaiseDisputeDialog";
import { DisputeStatusBadge } from "@/components/disputes/format";
import { AP_ROLES, MatchBadge, SIStatusBadge } from "@/components/payables/format";
import { formatDate, formatMoney, formatQuantity } from "@/components/purchasing/format";
import { Fact } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

const DONE: Record<SIAction, string> = { recheck: "Matched again", approve: "Approved for payment", pay: "Payment recorded" };

const CAME_IN: Record<string, string> = {
  supplysense: "From their SupplySense invoice",
  api: "From their system (partner API)",
  email: "By email (Document inbox)",
  manual: "Typed in by AP",
};

export function SupplierInvoiceDetail() {
  const { alias = "", id = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [invoice, setInvoice] = useState<SupplierInvoice | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [disputing, setDisputing] = useState(false);
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    try {
      setInvoice(await api.supplierInvoice(alias, id));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) setMissing(true);
      else toast.error(failure instanceof ApiError ? failure.message : "Could not load the invoice.");
    }
  }, [alias, id]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (missing) return <p className="text-muted-foreground">This invoice does not exist, or belongs to another company.</p>;
  if (company.kind === "loading" || invoice === null) return <Skeleton className="h-96" />;

  const canAct = company.canManage(...AP_ROLES);
  const open = ["received", "matched", "exception"].includes(invoice.status);
  const short = Number(invoice.amount_to_pay) < Number(invoice.invoice_total) - Number(invoice.credited_amount);
  const credited = Number(invoice.credited_amount) > 0;
  const disputeInProgress = invoice.dispute !== null && ["open", "proposed"].includes(invoice.dispute.status);
  const canDispute = canAct && invoice.connected && !disputeInProgress && ["matched", "exception"].includes(invoice.status);
  const money = (value: string | null) => (value === null ? "—" : formatMoney(value, invoice.currency));

  async function run(work: () => Promise<SupplierInvoice>, done: string) {
    setBusy(true);
    try {
      setInvoice(await work());
      toast.success(done);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
      setRejecting(false);
    }
  }
  const act = (action: SIAction) => run(() => api.supplierInvoiceAction(alias, id, action), DONE[action]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="space-y-1">
        <Button variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(`/c/${alias}/supplier-invoices`)}>
          <ArrowLeft aria-hidden="true" /> Supplier invoices
        </Button>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">{invoice.number}</h1>
            <SIStatusBadge status={invoice.status} />
          </div>
          {canAct && (
            <div className="flex flex-wrap gap-2">
              {open && <Button variant="outline" disabled={busy} onClick={() => act("recheck")}><RefreshCw aria-hidden="true" /> Match again</Button>}
              {canDispute && (
                <Button variant="outline" onClick={() => setDisputing(true)}><MessageSquareWarning aria-hidden="true" /> Raise dispute</Button>
              )}
              {open && <Button variant="outline" disabled={busy} onClick={() => { setReason(""); setRejecting(true); }}><X aria-hidden="true" /> Reject</Button>}
              {(invoice.status === "matched" || invoice.status === "exception") && (
                <Button disabled={busy || disputeInProgress || Number(invoice.amount_to_pay) <= 0} onClick={() => act("approve")}>
                  <ShieldCheck aria-hidden="true" /> Approve {money(invoice.amount_to_pay)}
                </Button>
              )}
              {invoice.status === "approved" && (
                <Button disabled={busy} onClick={() => act("pay")}><Banknote aria-hidden="true" /> Record payment</Button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Total label="Billed by the supplier" value={money(invoice.invoice_total)} />
        <Total label={credited ? "To pay after matching and credit" : "Payable after matching"} value={money(invoice.amount_to_pay)}
               tone={short ? "text-amber-700 dark:text-amber-400" : "text-emerald-700 dark:text-emerald-400"} />
        <Total label={invoice.paid_amount ? "Paid" : credited ? "Credit agreed in dispute" : "Difference"}
               value={invoice.paid_amount ? money(invoice.paid_amount) : credited ? money(invoice.credited_amount)
                 : money((Number(invoice.invoice_total) - Number(invoice.amount_to_pay)).toFixed(2))} />
      </div>

      {invoice.dispute && (
        <Card className={disputeInProgress ? "border-sky-600/30 bg-sky-500/5" : ""}>
          <CardContent className="flex flex-wrap items-center gap-3 text-sm">
            <span>Dispute</span>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(`/c/${alias}/disputes/${invoice.dispute!.id}`)}>
              {invoice.dispute.number}
            </Button>
            <DisputeStatusBadge status={invoice.dispute.status} escalated={invoice.dispute.escalated} />
            {disputeInProgress && <span className="text-muted-foreground">The invoice cannot be approved or paid until it is settled.</span>}
          </CardContent>
        </Card>
      )}
      {invoice.status === "exception" && !disputeInProgress && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="text-sm">
            Something does not agree with the purchase order or the deliveries — see each line below. Approving pays only
            the payable amount: goods that arrived, at the agreed price (up to {Number(invoice.price_tolerance_percent)}% above
            is accepted). Record a delivery and it is matched again by itself, raise a dispute{invoice.connected ? "" : " with the supplier"},
            or reject the invoice.
          </CardContent>
        </Card>
      )}
      {invoice.status === "rejected" && invoice.rejection_reason && (
        <Card className="border-red-600/30 bg-red-500/5">
          <CardContent className="text-sm"><span className="font-medium">Rejected:</span> {invoice.rejection_reason}</CardContent>
        </Card>
      )}
      {canAct && (invoice.status === "matched" || invoice.status === "exception") &&
        Number(invoice.payable_total) > Number(invoice.payment_approval_limit) && !company.canManage("owner", "admin") && (
        <p className="text-sm text-muted-foreground">
          Above the {money(invoice.payment_approval_limit)} payment approval limit: an owner or admin must approve it.
        </p>
      )}

      <Card>
        <CardContent className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground uppercase">Supplier</p>
            <p className="inline-flex items-center gap-1.5">
              {invoice.supplier_name}
              {invoice.connected && <Link2 className="size-3.5 text-muted-foreground" aria-label="Connected supplier" />}
            </p>
          </div>
          <Fact label="Their invoice" value={invoice.supplier_invoice_number} />
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground uppercase">Purchase order</p>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(`/c/${alias}/purchase-orders/${invoice.purchase_order_id}`)}>
              {invoice.purchase_order_number}
            </Button>
          </div>
          <Fact label="Came in" value={CAME_IN[invoice.channel] ?? "Typed in by AP"} />
          <Fact label="Invoice date" value={formatDate(invoice.invoice_date)} />
          <Fact label="Due" value={formatDate(invoice.due_date)} />
          {invoice.approved_at && <Fact label="Approved on" value={formatDate(invoice.approved_at)} />}
          {invoice.paid_at && <Fact label="Paid on" value={formatDate(invoice.paid_at)} />}
          {invoice.notes && <div className="sm:col-span-2 lg:col-span-4"><Fact label="Notes" value={invoice.notes} /></div>}
        </CardContent>
      </Card>

      <Card className="py-0">
        <CardHeader className="pt-6">
          <CardTitle>Three-way match</CardTitle>
          <CardDescription>Ordered price (PO) · received and not yet billed (deliveries) · billed (this invoice).</CardDescription>
        </CardHeader>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-10 pl-4">#</TableHead>
              <TableHead>Item</TableHead>
              <TableHead className="text-right">Billed</TableHead>
              <TableHead className="text-right">Received</TableHead>
              <TableHead className="text-right">Their price</TableHead>
              <TableHead className="text-right">PO price</TableHead>
              <TableHead>Result</TableHead>
              <TableHead className="pr-4 text-right">Payable</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {invoice.lines.map((line) => {
              const priceOver = line.match_status === "price_over";
              const shortLine = Number(line.matched_quantity) < Number(line.quantity);
              return (
                <TableRow key={line.id} className="align-top">
                  <TableCell className="pl-4 text-muted-foreground">{line.line_no}</TableCell>
                  <TableCell>
                    <p className="font-medium">{line.description}</p>
                    {line.match_note && <p className="mt-1 max-w-sm text-xs whitespace-normal text-muted-foreground">{line.match_note}</p>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)} {line.unit}</TableCell>
                  <TableCell className={cn("text-right tabular-nums", shortLine && "text-amber-700 dark:text-amber-400")}>
                    {formatQuantity(line.matched_quantity)} {line.unit}
                  </TableCell>
                  <TableCell className={cn("text-right tabular-nums", priceOver && "text-red-700 dark:text-red-400")}>{money(line.unit_price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{money(line.po_unit_price)}</TableCell>
                  <TableCell>{line.match_status && <MatchBadge status={line.match_status} />}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{money(line.payable_amount)}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableCell colSpan={7} className="pl-4 text-right">Payable</TableCell>
              <TableCell className="pr-4 text-right tabular-nums">{money(invoice.payable_total)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </Card>

      {canDispute && <RaiseDisputeDialog alias={alias} invoice={invoice} open={disputing} onOpenChange={setDisputing} />}

      <Dialog open={rejecting} onOpenChange={setRejecting}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Reject {invoice.number}?</DialogTitle>
            <DialogDescription>Nothing will be paid on it. Tell {invoice.supplier_name} why.</DialogDescription>
          </DialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="si-reason">Reason</Label>
            <Textarea id="si-reason" value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)}
                      placeholder="Wrong items delivered" />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setRejecting(false)}>Keep it</Button>
            <Button variant="destructive" disabled={busy || !reason.trim()}
                    onClick={() => run(() => api.rejectSupplierInvoice(alias, id, reason.trim()), "Invoice rejected")}>
              Reject invoice
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Total({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <Card className="gap-1 py-4">
      <CardContent className="space-y-1">
        <p className="text-xs font-medium text-muted-foreground uppercase">{label}</p>
        <p className={cn("text-2xl font-semibold tabular-nums", tone)}>{value}</p>
      </CardContent>
    </Card>
  );
}
