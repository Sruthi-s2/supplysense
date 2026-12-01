import { Boxes, Pencil, Plus, Search } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type Product } from "@/api";
import { formatMoney, formatQuantity } from "@/components/purchasing/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

export const CATALOGUE_ROLES = ["buyer", "sales", "owner", "admin"];
const PAGE = 100;

type Form = { sku: string; name: string; unit: string; unit_price: string; reorder_level: string; currency: string;
              on_hand: string; active: boolean };
const EMPTY: Form = { sku: "", name: "", unit: "each", unit_price: "", reorder_level: "", currency: "USD", on_hand: "", active: true };

export function CataloguePage() {
  const { alias = "" } = useParams();
  const company = useCompany(alias);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [view, setView] = useState("active");
  const [search, setSearch] = useState("");
  const [shown, setShown] = useState(PAGE);
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    api.products(alias, true).then(setProducts).catch((failure) => {
      setProducts([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load the catalogue.");
    });
  }, [alias]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (products ?? []).filter((p) =>
      (view === "all" || (view === "active" && p.active) || (view === "low" && p.active && p.low_stock) || (view === "inactive" && !p.active)) &&
      (!term || p.sku.toLowerCase().includes(term) || p.name.toLowerCase().includes(term)));
  }, [products, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const canManage = company.canManage(...CATALOGUE_ROLES);
  const low = (products ?? []).filter((p) => p.active && p.low_stock).length;
  const currency = products?.[0]?.currency ?? "USD";

  function open(product: Product | "new") {
    setError(null);
    setEditing(product);
    setForm(product === "new" ? { ...EMPTY, currency } : {
      sku: product.sku, name: product.name, unit: product.unit, unit_price: String(Number(product.unit_price)),
      reorder_level: product.reorder_level === null ? "" : String(Number(product.reorder_level)), currency: product.currency,
      on_hand: String(Number(product.stock_on_hand)), active: product.active,
    });
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form.sku.trim() || !form.name.trim()) return setError("Enter a SKU and a name.");
    if (form.unit_price === "" || !(Number(form.unit_price) >= 0)) return setError("Enter a price.");
    setSaving(true);
    try {
      const fields = { name: form.name.trim(), unit: form.unit.trim() || "each", unit_price: form.unit_price,
                       reorder_level: form.reorder_level === "" ? null : form.reorder_level };
      if (editing === "new") {
        await api.createProduct(alias, { ...fields, sku: form.sku.trim(), currency: form.currency });
        toast.success(`${form.sku.trim()} added`);
      } else if (editing) {
        await api.updateProduct(alias, editing.id, { ...fields, active: form.active });
        if (form.on_hand !== "" && Number(form.on_hand) !== Number(editing.stock_on_hand)) {
          await api.countStock(alias, editing.id, form.on_hand);
        }
        toast.success(`${editing.sku} saved`);
      }
      setEditing(null);
      load();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  const set = (change: Partial<Form>) => { setError(null); setForm((current) => ({ ...current, ...change })); };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Catalogue &amp; stock</h1>
          <p className="max-w-3xl text-muted-foreground">
            The products {company.company.name} buys and sells. Stock goes up when deliveries are recorded and down when orders ship.
            Pick them on order lines by typing their name.
          </p>
        </div>
        {canManage && <Button onClick={() => open("new")}><Plus aria-hidden="true" /> New product</Button>}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={view} onValueChange={(value) => { setView(value); setShown(PAGE); }}>
          <TabsList>
            <TabsTrigger value="active">Active</TabsTrigger>
            <TabsTrigger value="low">Low stock ({low})</TabsTrigger>
            <TabsTrigger value="inactive">Inactive</TabsTrigger>
            <TabsTrigger value="all">All</TabsTrigger>
          </TabsList>
        </Tabs>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input value={search} onChange={(e) => { setSearch(e.target.value); setShown(PAGE); }} placeholder="Search SKU or name"
                 className="w-72 pl-8" aria-label="Search products" />
        </div>
      </div>

      <Card className="py-0">
        {products === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <Boxes className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{products.length === 0 ? "No products yet" : "No products match"}</p>
          </div>
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="pl-4">SKU</TableHead>
                  <TableHead>Name</TableHead>
                  <TableHead>Unit</TableHead>
                  <TableHead className="text-right">Price</TableHead>
                  <TableHead className="text-right">On hand</TableHead>
                  <TableHead className="text-right">Reorder at</TableHead>
                  <TableHead className="w-12 pr-4" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {visible.slice(0, shown).map((p) => (
                  <TableRow key={p.id} className={cn(!p.active && "text-muted-foreground")}>
                    <TableCell className="pl-4 font-mono text-xs">{p.sku}</TableCell>
                    <TableCell className="font-medium">
                      {p.name}
                      {!p.active && <Badge variant="outline" className="ml-2">Inactive</Badge>}
                    </TableCell>
                    <TableCell>{p.unit}</TableCell>
                    <TableCell className="text-right tabular-nums">{formatMoney(p.unit_price, p.currency)}</TableCell>
                    <TableCell className={cn("text-right tabular-nums", (p.low_stock || Number(p.stock_on_hand) < 0) && "font-medium text-red-700 dark:text-red-400")}>
                      {formatQuantity(p.stock_on_hand)}{p.low_stock && p.active && " · low"}
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">{p.reorder_level === null ? "—" : formatQuantity(p.reorder_level)}</TableCell>
                    <TableCell className="pr-4">
                      {canManage && (
                        <Button variant="ghost" size="icon" aria-label={`Edit ${p.sku}`} onClick={() => open(p)}><Pencil aria-hidden="true" /></Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {visible.length > shown && (
              <div className="border-t p-3 text-center">
                <Button variant="ghost" onClick={() => setShown((n) => n + PAGE)}>Show more ({visible.length - shown} left)</Button>
              </div>
            )}
          </>
        )}
      </Card>

      <Dialog open={editing !== null} onOpenChange={(isOpen) => !isOpen && setEditing(null)}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={save} className="grid gap-4">
            <DialogHeader>
              <DialogTitle>{editing === "new" ? "New product" : `Edit ${editing?.sku ?? ""}`}</DialogTitle>
              <DialogDescription>{editing === "new" ? "The SKU is your own code and cannot change later." : "Change the details, or count the stock."}</DialogDescription>
            </DialogHeader>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field id="p-sku" label="SKU"><Input id="p-sku" value={form.sku} maxLength={40} disabled={editing !== "new"} onChange={(e) => set({ sku: e.target.value })} /></Field>
              <Field id="p-unit" label="Unit"><Input id="p-unit" value={form.unit} maxLength={20} onChange={(e) => set({ unit: e.target.value })} /></Field>
              <div className="sm:col-span-2"><Field id="p-name" label="Name"><Input id="p-name" value={form.name} maxLength={300} onChange={(e) => set({ name: e.target.value })} /></Field></div>
              <Field id="p-price" label={`Price (${form.currency})`}><Input id="p-price" type="number" min="0" step="any" value={form.unit_price} onChange={(e) => set({ unit_price: e.target.value })} /></Field>
              <Field id="p-reorder" label="Reorder at"><Input id="p-reorder" type="number" min="0" step="any" value={form.reorder_level} placeholder="No warning" onChange={(e) => set({ reorder_level: e.target.value })} /></Field>
              {editing !== "new" && (
                <>
                  <Field id="p-stock" label="Counted on hand"><Input id="p-stock" type="number" step="any" value={form.on_hand} onChange={(e) => set({ on_hand: e.target.value })} /></Field>
                  <label className="flex items-center gap-2 self-end pb-2 text-sm">
                    <input type="checkbox" className="size-4" checked={form.active} onChange={(e) => set({ active: e.target.checked })} /> Active
                  </label>
                </>
              )}
            </div>
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>Cancel</Button>
              <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Save"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return <div className="grid gap-2"><Label htmlFor={id}>{label}</Label>{children}</div>;
}
