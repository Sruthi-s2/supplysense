import { ArrowLeft, Ban, Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type CustomerInvoice } from "@/api";
import { formatDate, formatMoney, formatQuantity } from "@/components/purchasing/format";
import { DisputeStatusBadge } from "@/components/disputes/format";
import { Fact, INVOICE_ROLES, InvoiceStatusBadge } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableFooter, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCompany } from "@/hooks/use-company";

export function CustomerInvoiceDetail() {
  const { alias = "", id = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [invoice, setInvoice] = useState<CustomerInvoice | null>(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const load = useCallback(async () => {
    try {
      setInvoice(await api.customerInvoice(alias, id));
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

  const canInvoice = company.canManage(...INVOICE_ROLES);

  async function act(action: "issue" | "cancel") {
    setBusy(true);
    try {
      setInvoice(await api.invoiceAction(alias, id, action));
      toast.success(action === "issue" ? "Issued — the order is now invoiced" : "Invoice cancelled");
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
      setConfirmCancel(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <Button variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(`/c/${alias}/customer-invoices`)}>
          <ArrowLeft aria-hidden="true" /> Customer invoices
        </Button>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">{invoice.number}</h1>
            <InvoiceStatusBadge status={invoice.status} />
          </div>
          {canInvoice && (
            <div className="flex flex-wrap gap-2">
              {invoice.status === "paid" && invoice.paid_amount && Number(invoice.paid_amount) < Number(invoice.total) - Number(invoice.credit_amount) && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="text-sm">
            {invoice.customer_name} paid {formatMoney(invoice.paid_amount, invoice.currency)} of {formatMoney(invoice.total, invoice.currency)}:
            their three-way match pays only for goods they recorded as received, at the agreed price.
          </CardContent>
        </Card>
      )}
      {invoice.dispute && (
        <Card className={["open", "proposed"].includes(invoice.dispute.status) ? "border-amber-600/30 bg-amber-500/5" : ""}>
          <CardContent className="flex flex-wrap items-center gap-3 text-sm">
            <span>{invoice.customer_name} raised dispute</span>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(`/c/${alias}/disputes/${invoice.dispute!.id}`)}>
              {invoice.dispute.number}
            </Button>
            <DisputeStatusBadge status={invoice.dispute.status} escalated={invoice.dispute.escalated} />
          </CardContent>
        </Card>
      )}
      {invoice.status === "draft" && (
                <Button disabled={busy} onClick={() => act("issue")}><Send aria-hidden="true" /> Issue invoice</Button>
              )}
              {(invoice.status === "draft" || invoice.status === "issued") && (
                <Button variant="ghost" className="text-destructive" disabled={busy} onClick={() => setConfirmCancel(true)}>
                  <Ban aria-hidden="true" /> Cancel invoice
                </Button>
              )}
            </div>
          )}
        </div>
      </div>

      {invoice.status === "paid" && invoice.paid_amount && Number(invoice.paid_amount) < Number(invoice.total) - Number(invoice.credit_amount) && (
        <Card className="border-amber-600/30 bg-amber-500/5">
          <CardContent className="text-sm">
            {invoice.customer_name} paid {formatMoney(invoice.paid_amount, invoice.currency)} of {formatMoney(invoice.total, invoice.currency)}:
            their three-way match pays only for goods they recorded as received, at the agreed price.
          </CardContent>
        </Card>
      )}
      {invoice.dispute && (
        <Card className={["open", "proposed"].includes(invoice.dispute.status) ? "border-amber-600/30 bg-amber-500/5" : ""}>
          <CardContent className="flex flex-wrap items-center gap-3 text-sm">
            <span>{invoice.customer_name} raised dispute</span>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(`/c/${alias}/disputes/${invoice.dispute!.id}`)}>
              {invoice.dispute.number}
            </Button>
            <DisputeStatusBadge status={invoice.dispute.status} escalated={invoice.dispute.escalated} />
          </CardContent>
        </Card>
      )}
      {invoice.status === "draft" && (
        <p className="text-sm text-muted-foreground">A draft: check it, then issue it to send it to {invoice.customer_name}.</p>
      )}

      <Card>
        <CardContent className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Customer" value={invoice.customer_name} />
          <Fact label="Their reference" value={invoice.customer_reference ?? "—"} />
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground uppercase">Sales order</p>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(`/c/${alias}/sales-orders/${invoice.sales_order_id}`)}>
              {invoice.sales_order_number}
            </Button>
          </div>
          <Fact label="Total" value={formatMoney(invoice.total, invoice.currency)} />
          <Fact label="Invoice date" value={formatDate(invoice.invoice_date)} />
          <Fact label="Due" value={formatDate(invoice.due_date)} />
          {invoice.issued_at && <Fact label="Issued on" value={formatDate(invoice.issued_at)} />}
          {invoice.paid_at && <Fact label="Paid on" value={formatDate(invoice.paid_at)} />}
          {invoice.paid_amount && <Fact label="Amount paid" value={formatMoney(invoice.paid_amount, invoice.currency)} />}
          {Number(invoice.credit_amount) > 0 && <Fact label="Credit note" value={formatMoney(invoice.credit_amount, invoice.currency)} />}
          {invoice.cancelled_at && <Fact label="Cancelled on" value={formatDate(invoice.cancelled_at)} />}
          {invoice.notes && <div className="sm:col-span-2 lg:col-span-4"><Fact label="Notes" value={invoice.notes} /></div>}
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
            {invoice.lines.map((line) => (
              <TableRow key={line.id}>
                <TableCell className="pl-4 text-muted-foreground">{line.line_no}</TableCell>
                <TableCell className="font-medium">{line.description}</TableCell>
                <TableCell className="text-right tabular-nums">{formatQuantity(line.quantity)} {line.unit}</TableCell>
                <TableCell className="text-right tabular-nums">{formatMoney(line.unit_price, invoice.currency)}</TableCell>
                <TableCell className="pr-4 text-right tabular-nums">{formatMoney(line.amount, invoice.currency)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableCell colSpan={4} className="pl-4 text-right">Total due</TableCell>
              <TableCell className="pr-4 text-right tabular-nums">{formatMoney(invoice.total, invoice.currency)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      </Card>

      <Dialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Cancel {invoice.number}?</DialogTitle>
            <DialogDescription>
              The sales order goes back to “shipped”, so you can create a corrected invoice. Cancelled invoices are kept for the record.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmCancel(false)}>Keep it</Button>
            <Button variant="destructive" disabled={busy} onClick={() => act("cancel")}>Cancel invoice</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
