import { ArrowLeft, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type POLineInput, type Partner } from "@/api";
import { formatMoney } from "@/components/purchasing/format";
import { SALES_ROLES } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { CATALOGUE_LIST_ID, CatalogueOptions, useCatalogue } from "@/components/catalogue/useCatalogue";
import { useCompany } from "@/hooks/use-company";

const NEW_LINE: POLineInput = { description: "", quantity: "1", unit: "each", unit_price: "" };

const lineAmount = (line: POLineInput) => {
  const amount = Number(line.quantity) * Number(line.unit_price);
  return Number.isFinite(amount) ? Math.round(amount * 100) / 100 : 0;
};

// An order taken by phone or email from a customer that is not connected on SupplySense. It starts accepted.
export function SalesOrderForm() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [customers, setCustomers] = useState<Partner[] | null>(null);
  const [partnerId, setPartnerId] = useState("");
  const [reference, setReference] = useState("");
  const [requested, setRequested] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<POLineInput[]>([{ ...NEW_LINE }]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const catalogue = useCatalogue(alias, company.kind === "ready");

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.partners(alias)
      .then((partners) => setCustomers(partners.filter((p) => p.is_customer && p.connection_status !== "connected")))
      .catch((failure) => toast.error(failure instanceof ApiError ? failure.message : "Could not load the form."));
  }, [alias, company.kind]);

  if (company.kind === "loading" || (company.kind === "ready" && customers === null)) return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (!company.canManage(...SALES_ROLES)) {
    return <p className="text-muted-foreground">Only sales, owners and admins can create sales orders.</p>;
  }
  const offline = customers ?? [];

  const setLine = (index: number, change: Partial<POLineInput>) => {
    setError(null);
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...change } : line)));
  };
  const total = lines.reduce((sum, line) => sum + lineAmount(line), 0);
  const currency = offline.find((c) => c.id === partnerId)?.currency ?? "USD";

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!partnerId) return setError("Choose a customer.");
    const filled = lines.filter((line) => line.description.trim() || line.unit_price);
    if (filled.length === 0) return setError("Add at least one line.");
    for (const [index, line] of filled.entries()) {
      if (!line.description.trim()) return setError(`Line ${index + 1}: describe what they are ordering.`);
      if (!(Number(line.quantity) > 0)) return setError(`Line ${index + 1}: the quantity must be more than 0.`);
      if (line.unit_price === "" || !(Number(line.unit_price) >= 0)) return setError(`Line ${index + 1}: enter a unit price.`);
    }
    setSaving(true);
    try {
      const order = await api.createSalesOrder(alias, {
        partner_id: partnerId, customer_reference: reference.trim() || null, requested_date: requested || null,
        notes: notes.trim() || null,
        lines: filled.map((line) => ({ ...line, description: line.description.trim(), unit: line.unit.trim() || "each" })),
      });
      toast.success(`${order.number} created`);
      navigate(`/c/${alias}/sales-orders/${order.id}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  const back = `/c/${alias}/sales-orders`;

  return (
    <form onSubmit={save} className="mx-auto max-w-5xl space-y-6">
      <CatalogueOptions products={catalogue.products} />
      <div className="space-y-1">
        <Button type="button" variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(back)}>
          <ArrowLeft aria-hidden="true" /> Back
        </Button>
        <h1 className="text-3xl font-semibold tracking-tight">New sales order</h1>
        <p className="text-muted-foreground">
          For an order taken by phone or email. Connected customers' purchase orders arrive by themselves.
        </p>
      </div>

      <Card>
        <CardHeader><CardTitle>Order details</CardTitle></CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <div className="grid gap-2">
            <Label htmlFor="so-customer">Customer</Label>
            {offline.length === 0 ? (
              <p className="text-sm text-muted-foreground">No offline customers. Add one on the Partners page first.</p>
            ) : (
              <Select value={partnerId} onValueChange={(value) => { setError(null); setPartnerId(value); }}>
                <SelectTrigger id="so-customer" className="w-full"><SelectValue placeholder="Choose a customer" /></SelectTrigger>
                <SelectContent>
                  {offline.map((c) => <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>)}
                </SelectContent>
              </Select>
            )}
          </div>
          <div className="grid gap-2">
            <Label htmlFor="so-reference">Their reference</Label>
            <Input id="so-reference" value={reference} maxLength={50} onChange={(e) => setReference(e.target.value)}
                   placeholder="Their PO number, if they gave one" />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="so-requested">Wanted by</Label>
            <Input id="so-requested" type="date" value={requested} onChange={(e) => setRequested(e.target.value)} />
          </div>
          <div className="grid gap-2 md:col-span-2">
            <Label htmlFor="so-notes">Notes</Label>
            <Textarea id="so-notes" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Lines</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <div className="hidden grid-cols-[1fr_7rem_6rem_8rem_7rem_2.25rem] gap-2 text-xs font-medium text-muted-foreground md:grid">
            <span>Description</span><span>Quantity</span><span>Unit</span><span>Unit price</span><span className="text-right">Amount</span><span />
          </div>
          {lines.map((line, index) => (
            <div key={index} className="grid grid-cols-2 gap-2 md:grid-cols-[1fr_7rem_6rem_8rem_7rem_2.25rem] md:items-center">
              <Input className="col-span-2 md:col-span-1" value={line.description} placeholder="House espresso blend"
                     list={CATALOGUE_LIST_ID} aria-label={`Line ${index + 1} description`}
                     onChange={(e) => { setError(null); setLines((current) => current.map((l, i) => (i === index ? catalogue.describe(l, e.target.value) : l))); }} />
              <Input type="number" min="0" step="any" inputMode="decimal" value={line.quantity} className="text-right"
                     aria-label={`Line ${index + 1} quantity`} onChange={(e) => setLine(index, { quantity: e.target.value })} />
              <Input value={line.unit} aria-label={`Line ${index + 1} unit`} maxLength={20}
                     onChange={(e) => setLine(index, { unit: e.target.value })} />
              <Input type="number" min="0" step="any" inputMode="decimal" value={line.unit_price} placeholder="0.00"
                     className="text-right" aria-label={`Line ${index + 1} unit price`}
                     onChange={(e) => setLine(index, { unit_price: e.target.value })} />
              <span className="text-right text-sm tabular-nums">{formatMoney(lineAmount(line), currency)}</span>
              <Button type="button" variant="ghost" size="icon" aria-label={`Remove line ${index + 1}`}
                      disabled={lines.length === 1} onClick={() => setLines((current) => current.filter((_, i) => i !== index))}>
                <Trash2 aria-hidden="true" />
              </Button>
            </div>
          ))}
          <div className="flex items-center justify-between border-t pt-4">
            <Button type="button" variant="outline" size="sm" onClick={() => setLines((current) => [...current, { ...NEW_LINE }])}>
              <Plus aria-hidden="true" /> Add line
            </Button>
            <p className="text-lg font-semibold tabular-nums">Total {formatMoney(total, currency)}</p>
          </div>
        </CardContent>
      </Card>

      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={() => navigate(back)}>Cancel</Button>
        <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Create order"}</Button>
      </div>
    </form>
  );
}
