import { ArrowLeft, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type POLineInput, type Partner } from "@/api";
import { PURCHASING_ROLES } from "@/components/purchasing/PurchaseOrdersPage";
import { formatMoney } from "@/components/purchasing/format";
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

// Create a draft purchase order, or edit one (only drafts can change).
export function PurchaseOrderForm() {
  const { alias = "", id } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [suppliers, setSuppliers] = useState<Partner[] | null>(null);
  const [partnerId, setPartnerId] = useState("");
  const [expected, setExpected] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<POLineInput[]>([{ ...NEW_LINE }]);
  const [number, setNumber] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const catalogue = useCatalogue(alias, company.kind === "ready");

  useEffect(() => {
    if (company.kind !== "ready") return;
    (async () => {
      try {
        const partners = await api.partners(alias);
        setSuppliers(partners.filter((p) => p.is_supplier));
        if (id) {
          const order = await api.purchaseOrder(alias, id);
          if (order.status !== "draft") return navigate(`/c/${alias}/purchase-orders/${id}`, { replace: true });
          setNumber(order.number);
          setPartnerId(order.partner_id);
          setExpected(order.expected_date ?? "");
          setNotes(order.notes ?? "");
          setLines(order.lines.length ? order.lines.map(({ product_id, description, quantity, unit, unit_price }) =>
            ({ product_id, description, quantity: String(Number(quantity)), unit, unit_price: String(Number(unit_price)) })) : [{ ...NEW_LINE }]);
        }
      } catch (failure) {
        toast.error(failure instanceof ApiError ? failure.message : "Could not load the form.");
      }
    })();
  }, [alias, id, company.kind, navigate]);

  if (company.kind === "loading" || suppliers === null) return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (!company.canManage(...PURCHASING_ROLES)) {
    return <p className="text-muted-foreground">Only buyers, owners and admins can create purchase orders.</p>;
  }

  const setLine = (index: number, change: Partial<POLineInput>) => {
    setError(null);
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...change } : line)));
  };
  const total = lines.reduce((sum, line) => sum + lineAmount(line), 0);
  const currency = suppliers.find((s) => s.id === partnerId)?.currency ?? "USD";

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!partnerId) return setError("Choose a supplier.");
    const filled = lines.filter((line) => line.description.trim() || line.unit_price);
    for (const [index, line] of filled.entries()) {
      if (!line.description.trim()) return setError(`Line ${index + 1}: describe what you are ordering.`);
      if (!(Number(line.quantity) > 0)) return setError(`Line ${index + 1}: the quantity must be more than 0.`);
      if (line.unit_price === "" || !(Number(line.unit_price) >= 0)) return setError(`Line ${index + 1}: enter a unit price.`);
    }
    setSaving(true);
    try {
      const data = {
        partner_id: partnerId, expected_date: expected || null, notes: notes.trim() || null,
        lines: filled.map((line) => ({ ...line, description: line.description.trim(), unit: line.unit.trim() || "each" })),
      };
      const order = id ? await api.updatePurchaseOrder(alias, id, data) : await api.createPurchaseOrder(alias, data);
      toast.success(id ? `${order.number} saved` : `${order.number} created as a draft`);
      navigate(`/c/${alias}/purchase-orders/${order.id}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  const back = id ? `/c/${alias}/purchase-orders/${id}` : `/c/${alias}/purchase-orders`;

  return (
    <form onSubmit={save} className="mx-auto max-w-5xl space-y-6">
      <CatalogueOptions products={catalogue.products} />
      <div className="space-y-1">
        <Button type="button" variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(back)}>
          <ArrowLeft aria-hidden="true" /> Back
        </Button>
        <h1 className="text-3xl font-semibold tracking-tight">{number ? `Edit ${number}` : "New purchase order"}</h1>
        <p className="text-muted-foreground">Saved as a draft. You submit it for approval when it is ready.</p>
      </div>

      <Card>
        <CardHeader><CardTitle>Order details</CardTitle></CardHeader>
        <CardContent className="grid gap-5 md:grid-cols-2">
          <div className="grid gap-2">
            <Label htmlFor="po-supplier">Supplier</Label>
            {suppliers.length === 0 ? (
              <p className="text-sm text-muted-foreground">No suppliers yet. Add one on the Partners page first.</p>
            ) : (
              <Select value={partnerId} onValueChange={(value) => { setError(null); setPartnerId(value); }}>
                <SelectTrigger id="po-supplier" className="w-full"><SelectValue placeholder="Choose a supplier" /></SelectTrigger>
                <SelectContent>
                  {suppliers.map((s) => <SelectItem key={s.id} value={s.id}>{s.name}</SelectItem>)}
                </SelectContent>
              </Select>
            )}
          </div>
          <div className="grid gap-2">
            <Label htmlFor="po-expected">Expected delivery</Label>
            <Input id="po-expected" type="date" value={expected} onChange={(e) => setExpected(e.target.value)} />
          </div>
          <div className="grid gap-2 md:col-span-2">
            <Label htmlFor="po-notes">Notes for the supplier</Label>
            <Textarea id="po-notes" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000}
                      placeholder="Delivery address, opening hours, anything they should know" />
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
              <Input className="col-span-2 md:col-span-1" value={line.description} placeholder="Colombia Huila green beans"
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
        <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Save draft"}</Button>
      </div>
    </form>
  );
}
