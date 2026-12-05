import { FileText, KeyRound, Package, Plus, RefreshCw, Send, Trash2, Unplug } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ApiError } from "@/api";
import { Logo } from "@/components/Logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

// The partner demo page: it plays a partner's OWN software (a customer's till system, a supplier's billing system)
// talking to a SupplySense company through the Partner API with its key. In real life that software sends the same
// calls by itself; this page only makes the demo visible. It is outside the sign-in on purpose: partners are not
// SupplySense users. The key is kept in this page's memory only (never stored in the browser).

interface Caller { company: string; partner: string; scopes: string[] }
interface Product { sku: string; name: string; unit: string; unit_price: string; currency: string }
interface PoLine { line_no: number; description: string; quantity: string; unit: string; unit_price: string; received_quantity: string }
interface PurchaseOrder { number: string; status: string; currency: string; lines: PoLine[] }
interface SentOrder { id: string; number: string; order_reference: string | null; status: string; currency: string; total: string; rejection_reason: string | null; created_at: string }
interface SentInvoice { id: string; number: string; invoice_number: string; purchase_order_number: string; status: string; currency: string; invoice_total: string; paid_amount: string | null; rejection_reason: string | null; created_at: string }

function newId() {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

async function call<T>(key: string, method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/partner-api/v1${path}`, {
    method,
    headers: {
      Accept: "application/json",
      "X-API-Key": key,
      // A new Idempotency-Key per send: if the network drops and the page retries, nothing is created twice.
      ...(body !== undefined ? { "Content-Type": "application/json", "Idempotency-Key": newId() } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = Array.isArray(data.detail) ? data.detail[0]?.msg : data.detail;
    throw new ApiError(response.status, detail ?? response.statusText);
  }
  return response.json() as Promise<T>;
}

const money = (value: string | number, currency = "USD") =>
  new Intl.NumberFormat("en-US", { style: "currency", currency }).format(Number(value));
const today = () => new Date().toISOString().slice(0, 10);
const shortRef = (start: string) => `${start}-${Math.floor(1000 + Math.random() * 9000)}`;

const STATUS_STYLE: Record<string, string> = {
  new: "border-amber-600/30 bg-amber-500/10 text-amber-700",
  in_review: "border-amber-600/30 bg-amber-500/10 text-amber-700",
  accepted: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700",
  approved: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700",
  shipped: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700",
  invoiced: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700",
  paid: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700",
  rejected: "border-red-600/30 bg-red-500/10 text-red-700",
  cancelled: "text-muted-foreground",
};
const STATUS_LABEL: Record<string, string> = { new: "Waiting for approval", in_review: "Waiting for approval" };

function StatusBadge({ status }: { status: string }) {
  return <Badge variant="outline" className={STATUS_STYLE[status]}>{STATUS_LABEL[status] ?? status.replace("_", " ")}</Badge>;
}

export function PartnerPortal() {
  const [keyInput, setKeyInput] = useState("");
  const [key, setKey] = useState<string | null>(null);
  const [caller, setCaller] = useState<Caller | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function connect(event: FormEvent) {
    event.preventDefault();
    const value = keyInput.trim();
    if (!value) return setError("Paste the partner's API key.");
    setBusy(true);
    setError(null);
    try {
      setCaller(await call<Caller>(value, "GET", "/me"));
      setKey(value);
      setKeyInput("");
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not reach SupplySense.");
    } finally {
      setBusy(false);
    }
  }

  function disconnect() {
    setKey(null);
    setCaller(null);
  }

  const canOrder = caller?.scopes.includes("orders:write") ?? false;
  const canInvoice = caller?.scopes.includes("invoices:write") ?? false;

  return (
    <div className="min-h-svh bg-muted/40">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
          <div className="flex items-center gap-3">
            <Logo />
            <Badge variant="secondary">Partner system · demo</Badge>
          </div>
          {caller && (
            <Button variant="ghost" size="sm" onClick={disconnect}><Unplug aria-hidden="true" /> Disconnect</Button>
          )}
        </div>
      </header>

      <main className="mx-auto grid max-w-5xl gap-6 px-4 py-8">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">
            {caller ? `${caller.partner}'s system` : "A partner's own system"}
          </h1>
          <p className="max-w-3xl text-muted-foreground">
            This page plays the software of a business that is not on SupplySense (for example a café's ordering system or
            a supplier's billing system). It sends orders and invoices to a SupplySense company through the Partner API.
            In real life their software does this by itself; everything it sends waits for a person at
            {caller ? ` ${caller.company}` : " the SupplySense company"} to approve.
          </p>
        </div>

        {!caller || !key ? (
          <Card className="max-w-xl">
            <CardHeader>
              <CardTitle className="flex items-center gap-2"><KeyRound className="size-4" aria-hidden="true" /> Connect with the partner's key</CardTitle>
              <CardDescription>
                In SupplySense: Partners → ⋯ next to the partner → API access → Create key. The key stays in this page only.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={connect} className="grid gap-3">
                <div className="grid gap-2">
                  <Label htmlFor="partner-key">Partner API key</Label>
                  <Input id="partner-key" type="password" autoComplete="off" value={keyInput} placeholder="ssk_…"
                         onChange={(e) => { setKeyInput(e.target.value); setError(null); }} />
                </div>
                {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                <Button type="submit" disabled={busy} className="justify-self-start">Connect</Button>
              </form>
            </CardContent>
          </Card>
        ) : (
          <Connected apiKey={key} caller={caller} canOrder={canOrder} canInvoice={canInvoice} />
        )}
      </main>
    </div>
  );
}

function Connected({ apiKey, caller, canOrder, canInvoice }: {
  apiKey: string; caller: Caller; canOrder: boolean; canInvoice: boolean;
}) {
  const [orders, setOrders] = useState<SentOrder[]>([]);
  const [invoices, setInvoices] = useState<SentInvoice[]>([]);

  const refresh = useCallback(async () => {
    try {
      const [o, i] = await Promise.all([
        canOrder ? call<SentOrder[]>(apiKey, "GET", "/orders") : Promise.resolve([]),
        canInvoice ? call<SentInvoice[]>(apiKey, "GET", "/invoices") : Promise.resolve([]),
      ]);
      setOrders(o);
      setInvoices(i);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not load what was sent.");
    }
  }, [apiKey, canOrder, canInvoice]);

  useEffect(() => { refresh(); }, [refresh]);

  const first = canOrder ? "order" : "invoice";
  return (
    <div className="grid gap-6">
      <p className="text-sm">
        Connected as <span className="font-medium">{caller.partner}</span> to <span className="font-medium">{caller.company}</span>.
      </p>
      <Tabs defaultValue={first}>
        <TabsList>
          {canOrder && <TabsTrigger value="order"><Package aria-hidden="true" /> Send an order</TabsTrigger>}
          {canInvoice && <TabsTrigger value="invoice"><FileText aria-hidden="true" /> Send an invoice</TabsTrigger>}
        </TabsList>
        {canOrder && <TabsContent value="order"><OrderForm apiKey={apiKey} onSent={refresh} /></TabsContent>}
        {canInvoice && <TabsContent value="invoice"><InvoiceForm apiKey={apiKey} onSent={refresh} /></TabsContent>}
      </Tabs>

      <Card className="py-0">
        <div className="flex items-center justify-between px-4 pt-4">
          <h2 className="font-semibold">What this system sent</h2>
          <Button variant="ghost" size="sm" onClick={refresh}><RefreshCw aria-hidden="true" /> Refresh</Button>
        </div>
        {orders.length === 0 && invoices.length === 0 ? (
          <p className="px-4 pb-6 pt-2 text-sm text-muted-foreground">Nothing sent yet.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Type</TableHead>
                <TableHead>Your reference</TableHead>
                <TableHead>Their number</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="pr-4 text-right">Amount</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {orders.map((o) => (
                <TableRow key={o.id}>
                  <TableCell className="pl-4">Order</TableCell>
                  <TableCell>{o.order_reference}</TableCell>
                  <TableCell className="text-muted-foreground">{o.number}</TableCell>
                  <TableCell><StatusBadge status={o.status} />{o.rejection_reason && <span className="ml-2 text-xs text-muted-foreground">{o.rejection_reason}</span>}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{money(o.total, o.currency)}</TableCell>
                </TableRow>
              ))}
              {invoices.map((i) => (
                <TableRow key={i.id}>
                  <TableCell className="pl-4">Invoice</TableCell>
                  <TableCell>{i.invoice_number} <span className="text-xs text-muted-foreground">for {i.purchase_order_number}</span></TableCell>
                  <TableCell className="text-muted-foreground">{i.number}</TableCell>
                  <TableCell><StatusBadge status={i.status} />{i.rejection_reason && <span className="ml-2 text-xs text-muted-foreground">{i.rejection_reason}</span>}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">{money(i.invoice_total, i.currency)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}

const selectClass = "h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm shadow-xs";

function OrderForm({ apiKey, onSent }: { apiKey: string; onSent: () => void }) {
  const [products, setProducts] = useState<Product[]>([]);
  const [reference, setReference] = useState(() => shortRef("PO"));
  const [wanted, setWanted] = useState("");
  const [lines, setLines] = useState<{ sku: string; quantity: string }[]>([{ sku: "", quantity: "1" }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    call<Product[]>(apiKey, "GET", "/products").then((list) => {
      setProducts(list);
      setLines((current) => current.map((l) => (l.sku ? l : { ...l, sku: list[0]?.sku ?? "" })));
    }).catch(() => setProducts([]));
  }, [apiKey]);

  const bySku = useMemo(() => Object.fromEntries(products.map((p) => [p.sku, p])), [products]);
  const total = lines.reduce((sum, l) => sum + Number(bySku[l.sku]?.unit_price ?? 0) * Number(l.quantity || 0), 0);
  const set = (index: number, change: Partial<{ sku: string; quantity: string }>) =>
    setLines((current) => current.map((l, i) => (i === index ? { ...l, ...change } : l)));

  async function send(event: FormEvent) {
    event.preventDefault();
    const chosen = lines.filter((l) => l.sku && Number(l.quantity) > 0);
    if (!reference.trim()) return setError("Enter your order number.");
    if (chosen.length === 0) return setError("Add at least one product with a quantity.");
    setBusy(true);
    setError(null);
    try {
      const sent = await call<SentOrder>(apiKey, "POST", "/orders", {
        order_reference: reference.trim(), requested_date: wanted || null,
        lines: chosen.map((l) => ({ sku: l.sku, quantity: l.quantity })),
      });
      toast.success(`Order ${sent.order_reference} sent: it arrived as ${sent.number}, waiting for approval`);
      setReference(shortRef("PO"));
      setLines([{ sku: products[0]?.sku ?? "", quantity: "1" }]);
      onSent();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not send the order.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardContent>
        <form onSubmit={send} className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="grid gap-2">
              <Label htmlFor="order-ref">Your order number</Label>
              <Input id="order-ref" value={reference} onChange={(e) => setReference(e.target.value)} />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="order-wanted">Wanted by (optional)</Label>
              <Input id="order-wanted" type="date" value={wanted} onChange={(e) => setWanted(e.target.value)} />
            </div>
          </div>

          <div className="grid gap-2">
            <p className="text-sm font-medium">Products (from their catalogue)</p>
            {products.length === 0 && <p className="text-sm text-muted-foreground">They have no products in their catalogue yet.</p>}
            {lines.map((line, index) => (
              <div key={index} className="grid grid-cols-[1fr_7rem_6rem_2.25rem] items-center gap-2">
                <select aria-label={`Product ${index + 1}`} className={selectClass} value={line.sku}
                        onChange={(e) => set(index, { sku: e.target.value })}>
                  {products.map((p) => (
                    <option key={p.sku} value={p.sku}>{p.sku} · {p.name} ({money(p.unit_price, p.currency)} / {p.unit})</option>
                  ))}
                </select>
                <Input aria-label={`Quantity ${index + 1}`} type="number" min="0" step="any" value={line.quantity}
                       onChange={(e) => set(index, { quantity: e.target.value })} />
                <span className="text-right text-sm tabular-nums">
                  {money(Number(bySku[line.sku]?.unit_price ?? 0) * Number(line.quantity || 0))}
                </span>
                <Button type="button" variant="ghost" size="icon" aria-label={`Remove line ${index + 1}`}
                        disabled={lines.length === 1} onClick={() => setLines((c) => c.filter((_, i) => i !== index))}>
                  <Trash2 aria-hidden="true" />
                </Button>
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" className="justify-self-start" disabled={products.length === 0}
                    onClick={() => setLines((c) => [...c, { sku: products[0]?.sku ?? "", quantity: "1" }])}>
              <Plus aria-hidden="true" /> Add product
            </Button>
          </div>

          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">At list prices: <span className="font-medium text-foreground">{money(total)}</span></p>
            <Button type="submit" disabled={busy || products.length === 0}><Send aria-hidden="true" /> Send order</Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function InvoiceForm({ apiKey, onSent }: { apiKey: string; onSent: () => void }) {
  const [orders, setOrders] = useState<PurchaseOrder[] | null>(null);
  const [poNumber, setPoNumber] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState(() => shortRef("INV"));
  const [invoiceDate, setInvoiceDate] = useState(today);
  const [lines, setLines] = useState<{ line_no: number; include: boolean; quantity: string; unit_price: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    call<PurchaseOrder[]>(apiKey, "GET", "/purchase-orders").then(setOrders).catch(() => setOrders([]));
  }, [apiKey]);
  useEffect(load, [load]);

  const po = orders?.find((o) => o.number === poNumber) ?? null;
  useEffect(() => {
    setLines(po ? po.lines.map((l) => ({ line_no: l.line_no, include: true, quantity: String(Number(l.quantity)),
                                         unit_price: String(Number(l.unit_price)) })) : []);
  }, [po]);
  useEffect(() => {
    if (!poNumber && orders && orders.length > 0) setPoNumber(orders[0]!.number);
  }, [orders, poNumber]);

  const set = (index: number, change: Partial<(typeof lines)[number]>) =>
    setLines((current) => current.map((l, i) => (i === index ? { ...l, ...change } : l)));
  const total = lines.filter((l) => l.include).reduce((sum, l) => sum + Number(l.quantity || 0) * Number(l.unit_price || 0), 0);

  async function send(event: FormEvent) {
    event.preventDefault();
    const chosen = lines.filter((l) => l.include && Number(l.quantity) > 0);
    if (!po) return setError("Choose the purchase order you are billing.");
    if (!invoiceNumber.trim()) return setError("Enter your invoice number.");
    if (chosen.length === 0) return setError("Bill at least one line.");
    setBusy(true);
    setError(null);
    try {
      const sent = await call<SentInvoice>(apiKey, "POST", "/invoices", {
        purchase_order_number: po.number, invoice_number: invoiceNumber.trim(), invoice_date: invoiceDate,
        lines: chosen.map((l) => ({ line_no: l.line_no, quantity: l.quantity, unit_price: l.unit_price })),
      });
      toast.success(`Invoice ${sent.invoice_number} sent: it arrived as ${sent.number}, waiting for approval`);
      setInvoiceNumber(shortRef("INV"));
      onSent();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not send the invoice.");
    } finally {
      setBusy(false);
    }
  }

  if (orders === null) return <p className="text-sm text-muted-foreground">Loading their purchase orders…</p>;
  if (orders.length === 0) {
    return (
      <Card><CardContent className="flex items-center justify-between gap-3 text-sm">
        <span className="text-muted-foreground">They have no purchase orders sent to you that can be billed yet.</span>
        <Button variant="ghost" size="sm" onClick={load}><RefreshCw aria-hidden="true" /> Check again</Button>
      </CardContent></Card>
    );
  }
  return (
    <Card>
      <CardContent>
        <form onSubmit={send} className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="grid gap-2">
              <Label htmlFor="invoice-po">Their purchase order</Label>
              <select id="invoice-po" className={selectClass} value={poNumber} onChange={(e) => setPoNumber(e.target.value)}>
                {orders.map((o) => <option key={o.number} value={o.number}>{o.number}</option>)}
              </select>
            </div>
            <div className="grid gap-2">
              <Label htmlFor="invoice-number">Your invoice number</Label>
              <Input id="invoice-number" value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="invoice-date">Invoice date</Label>
              <Input id="invoice-date" type="date" value={invoiceDate} onChange={(e) => setInvoiceDate(e.target.value)} />
            </div>
          </div>

          <div className="grid gap-2">
            <p className="text-sm font-medium">Lines on {po?.number}</p>
            {po?.lines.map((poLine, index) => {
              const line = lines[index];
              if (!line) return null;
              return (
                <div key={poLine.line_no} className="grid grid-cols-[1.5rem_1fr_6rem_7rem_6rem] items-center gap-2 text-sm">
                  <input type="checkbox" aria-label={`Bill line ${poLine.line_no}`} checked={line.include}
                         onChange={(e) => set(index, { include: e.target.checked })} />
                  <span>{poLine.line_no}. {poLine.description} <span className="text-xs text-muted-foreground">(ordered {Number(poLine.quantity)} {poLine.unit})</span></span>
                  <Input aria-label={`Quantity line ${poLine.line_no}`} type="number" min="0" step="any" value={line.quantity}
                         onChange={(e) => set(index, { quantity: e.target.value })} />
                  <Input aria-label={`Price line ${poLine.line_no}`} type="number" min="0" step="any" value={line.unit_price}
                         onChange={(e) => set(index, { unit_price: e.target.value })} />
                  <span className="text-right tabular-nums">{money(Number(line.quantity || 0) * Number(line.unit_price || 0), po.currency)}</span>
                </div>
              );
            })}
          </div>

          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">Invoice total: <span className="font-medium text-foreground">{money(total, po?.currency)}</span></p>
            <Button type="submit" disabled={busy}><Send aria-hidden="true" /> Send invoice</Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
