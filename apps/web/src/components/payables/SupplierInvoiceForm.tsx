import { ArrowLeft, FileUp, Loader2, Sparkles } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { agentsApi, ApiError, api, type DocumentRead, type PurchaseOrder, type PurchaseOrderSummary } from "@/api";
import { AP_ROLES } from "@/components/payables/format";
import { formatMoney, formatQuantity } from "@/components/purchasing/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useCompany } from "@/hooks/use-company";

type Line = { purchase_order_line_id: string; include: boolean; quantity: string; unit_price: string };

const today = () => new Date().toISOString().slice(0, 10);

// Type in a paper, PDF or email bill from a supplier that is not on SupplySense, against one of its POs.
export function SupplierInvoiceForm() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [orders, setOrders] = useState<PurchaseOrderSummary[] | null>(null);
  const [poId, setPoId] = useState("");
  const [po, setPo] = useState<PurchaseOrder | null>(null);
  const [number, setNumber] = useState("");
  const [invoiceDate, setInvoiceDate] = useState(today());
  const [dueDate, setDueDate] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [reading, setReading] = useState(false);
  const [read, setRead] = useState<DocumentRead | null>(null);

  useEffect(() => {
    if (company.kind !== "ready") return;
    (async () => {
      try {
        const [all, partners] = await Promise.all([api.purchaseOrders(alias), api.partners(alias, true)]);
        const offline = new Set(partners.filter((p) => p.connection_status !== "connected").map((p) => p.id));
        setOrders(all.filter((o) => ["sent", "partially_received", "received"].includes(o.status) && offline.has(o.partner_id)));
      } catch (failure) {
        toast.error(failure instanceof ApiError ? failure.message : "Could not load the form.");
        setOrders([]);
      }
    })();
  }, [alias, company.kind]);

  async function choose(id: string, fromDocument?: DocumentRead) {
    setPoId(id);
    setError(null);
    try {
      const order = await api.purchaseOrder(alias, id);
      setPo(order);
      // Start from what was ordered at the agreed price (or what the Document agent read); change it to the bill.
      const found = new Map((fromDocument?.lines ?? []).map((l) => [l.purchase_order_line_id, l]));
      setLines(order.lines.map((line) => {
        const fromBill = found.get(line.id);
        return {
          purchase_order_line_id: line.id, include: fromDocument ? Boolean(fromBill) : true,
          quantity: String(Number(fromBill?.quantity ?? line.quantity)),
          unit_price: String(Number(fromBill?.unit_price ?? line.unit_price)),
        };
      }));
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not load the purchase order.");
    }
  }

  // The Document agent reads the file and fills in the form; nothing is saved until the person clicks Save.
  async function readFile(file: File) {
    setReading(true);
    setError(null);
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      const result = await agentsApi.readDocument(alias, file.name, file.type || "application/pdf", btoa(binary));
      setRead(result);
      if (result.read.supplier_invoice_number) setNumber(result.read.supplier_invoice_number);
      if (result.read.invoice_date) setInvoiceDate(result.read.invoice_date);
      if (result.read.due_date) setDueDate(result.read.due_date);
      setNotes(`Read by the Document agent from ${file.name}.`);
      if (result.purchase_order_id && (orders ?? []).some((o) => o.id === result.purchase_order_id)) {
        await choose(result.purchase_order_id, result);
      }
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not read the file.");
    } finally {
      setReading(false);
    }
  }

  if (company.kind === "loading" || (company.kind === "ready" && orders === null)) return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (!company.canManage(...AP_ROLES)) return <p className="text-muted-foreground">Only AP, owners and admins can enter supplier invoices.</p>;

  const setLine = (index: number, change: Partial<Line>) => {
    setError(null);
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...change } : line)));
  };
  const chosen = lines.filter((line) => line.include);
  const total = chosen.reduce((sum, line) => sum + Number(line.quantity) * Number(line.unit_price), 0);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!poId) return setError("Choose the purchase order this bill is for.");
    if (!number.trim()) return setError("Enter the invoice number printed on the bill.");
    if (chosen.length === 0) return setError("Include at least one line.");
    for (const line of chosen) {
      if (!(Number(line.quantity) > 0) || line.unit_price === "" || !(Number(line.unit_price) >= 0)) {
        return setError("Every included line needs a quantity above 0 and a unit price.");
      }
    }
    setSaving(true);
    try {
      const invoice = await api.createSupplierInvoice(alias, {
        purchase_order_id: poId, supplier_invoice_number: number.trim(), invoice_date: invoiceDate,
        due_date: dueDate || null, notes: notes.trim() || null,
        lines: chosen.map(({ purchase_order_line_id, quantity, unit_price }) => ({ purchase_order_line_id, quantity, unit_price })),
      });
      toast.success(`${invoice.number} entered — ${invoice.status === "matched" ? "it matches" : "check the exceptions"}`);
      navigate(`/c/${alias}/supplier-invoices/${invoice.id}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  const back = `/c/${alias}/supplier-invoices`;
  const currency = po?.currency ?? "USD";

  return (
    <form onSubmit={save} className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <Button type="button" variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(back)}>
          <ArrowLeft aria-hidden="true" /> Back
        </Button>
        <h1 className="text-3xl font-semibold tracking-tight">Enter a supplier invoice</h1>
        <p className="text-muted-foreground">For bills from suppliers that are not connected. It is matched as soon as you save it.</p>
      </div>

      <Card className="border-primary/40 bg-primary/5">
        <CardContent className="flex flex-wrap items-center gap-3">
          <Sparkles className="size-5 text-primary" aria-hidden="true" />
          <p className="flex-1 text-sm">
            <span className="font-medium">Document agent:</span> upload the bill (PDF or photo) and it fills in this form.
            Check everything before saving.
          </p>
          <Button type="button" variant="outline" disabled={reading} asChild>
            <label className="cursor-pointer">
              {reading ? <Loader2 className="animate-spin" aria-hidden="true" /> : <FileUp aria-hidden="true" />}
              {reading ? "Reading…" : "Read from a file"}
              <input type="file" className="sr-only" aria-label="Invoice file" accept="application/pdf,image/png,image/jpeg,image/webp"
                     disabled={reading} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void readFile(f); }} />
            </label>
          </Button>
          {read && (
            <div className="w-full space-y-1 border-t pt-3 text-sm" role="status">
              <p>
                Read by {read.model}{read.read.supplier_name ? ` · ${read.read.supplier_name}` : ""}
                {read.purchase_order_number ? ` · matched to ${read.purchase_order_number}` : ""}
                {read.read.total ? ` · total on the bill ${formatMoney(read.read.total, read.read.currency ?? "USD")}` : ""}
              </p>
              {[...read.warnings, ...read.unmatched.map((u) => `Not on the purchase order: ${u}`)].map((w) => (
                <p key={w} className="text-amber-700 dark:text-amber-400">⚠ {w}</p>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>The bill</CardTitle></CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <div className="grid gap-2">
            <Label htmlFor="si-po">Purchase order</Label>
            {(orders ?? []).length === 0 ? (
              <p className="text-sm text-muted-foreground">No sent purchase orders to offline suppliers.</p>
            ) : (
              <Select value={poId} onValueChange={choose}>
                <SelectTrigger id="si-po" className="w-full"><SelectValue placeholder="Choose a purchase order" /></SelectTrigger>
                <SelectContent>
                  {(orders ?? []).map((o) => <SelectItem key={o.id} value={o.id}>{o.number} · {o.supplier_name}</SelectItem>)}
                </SelectContent>
              </Select>
            )}
          </div>
          <div className="grid gap-2">
            <Label htmlFor="si-number">Their invoice number</Label>
            <Input id="si-number" value={number} maxLength={50} onChange={(e) => setNumber(e.target.value)} placeholder="DF-7781" />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="si-date">Invoice date</Label>
            <Input id="si-date" type="date" value={invoiceDate} onChange={(e) => setInvoiceDate(e.target.value)} />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="si-due">Due date</Label>
            <Input id="si-due" type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            <p className="text-xs text-muted-foreground">Leave empty to use the supplier's payment terms.</p>
          </div>
          <div className="grid gap-2 md:col-span-2">
            <Label htmlFor="si-notes">Notes</Label>
            <Textarea id="si-notes" value={notes} maxLength={1000} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </CardContent>
      </Card>

      {po && (
        <Card>
          <CardHeader><CardTitle>What the bill says</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            <div className="hidden grid-cols-[1.5rem_1fr_9rem_7rem_8rem] gap-2 text-xs font-medium text-muted-foreground md:grid">
              <span /><span>Item (ordered · received)</span><span>Billed quantity</span><span>Billed price</span><span className="text-right">Amount</span>
            </div>
            {po.lines.map((poLine, index) => {
              const line = lines[index]!;
              return (
                <div key={poLine.id} className="grid grid-cols-2 items-center gap-2 md:grid-cols-[1.5rem_1fr_9rem_7rem_8rem]">
                  <input type="checkbox" className="size-4" checked={line.include} aria-label={`Include ${poLine.description}`}
                         onChange={(e) => setLine(index, { include: e.target.checked })} />
                  <div className="text-sm">
                    <p className="font-medium">{poLine.description}</p>
                    <p className="text-xs text-muted-foreground">
                      Ordered {formatQuantity(poLine.quantity)} {poLine.unit} at {formatMoney(poLine.unit_price, currency)} ·
                      received {formatQuantity(poLine.received_quantity)} {poLine.unit}
                    </p>
                  </div>
                  <Input type="number" min="0" step="any" value={line.quantity} disabled={!line.include} className="text-right"
                         aria-label={`${poLine.description} billed quantity`} onChange={(e) => setLine(index, { quantity: e.target.value })} />
                  <Input type="number" min="0" step="any" value={line.unit_price} disabled={!line.include} className="text-right"
                         aria-label={`${poLine.description} billed price`} onChange={(e) => setLine(index, { unit_price: e.target.value })} />
                  <span className="text-right text-sm tabular-nums">
                    {line.include ? formatMoney(Number(line.quantity) * Number(line.unit_price), currency) : "—"}
                  </span>
                </div>
              );
            })}
            <p className="border-t pt-4 text-right text-lg font-semibold tabular-nums">Billed {formatMoney(total, currency)}</p>
          </CardContent>
        </Card>
      )}

      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={() => navigate(back)}>Cancel</Button>
        <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Save and match"}</Button>
      </div>
    </form>
  );
}
