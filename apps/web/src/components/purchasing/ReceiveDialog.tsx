import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type PurchaseOrder } from "@/api";
import { formatQuantity } from "@/components/purchasing/format";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

// Rounded to the 3 decimals quantities are stored with, so 0.3 - 0.1 shows 0.2 and not 0.19999999999999998.
const stillToCome = (line: { quantity: string; received_quantity: string }) =>
  Math.max(0, Number((Number(line.quantity) - Number(line.received_quantity)).toFixed(3)));

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in the person's own time zone

// Record what arrived in one delivery. Each line starts with everything still to come; change it if less arrived.
export function ReceiveDialog({ alias, order, open, onOpenChange, onReceived }: {
  alias: string; order: PurchaseOrder; open: boolean; onOpenChange: (open: boolean) => void;
  onReceived: (order: PurchaseOrder) => void;
}) {
  const openLines = order.lines.filter((line) => stillToCome(line) > 0);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [date, setDate] = useState(today());
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setDate(today());
    setNotes("");
    setQuantities(Object.fromEntries(order.lines.map((line) =>
      [line.id, String(stillToCome(line))])));
  }, [open, order]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const lines = openLines
      .map((line) => ({ purchase_order_line_id: line.id, quantity: quantities[line.id]?.trim() ?? "" }))
      .filter((line) => line.quantity !== "" && Number(line.quantity) !== 0);
    if (lines.some((line) => !(Number(line.quantity) > 0))) return setError("Quantities must be more than 0.");
    if (lines.length === 0) return setError("Enter what arrived on at least one line.");
    setSaving(true);
    try {
      const updated = await api.receiveGoods(alias, order.id, { received_date: date || null, notes: notes.trim() || null, lines });
      toast.success(updated.status === "received" ? `${order.number} fully received` : "Delivery recorded");
      onOpenChange(false);
      onReceived(updated);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not record it. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <form onSubmit={submit} className="grid gap-5">
          <DialogHeader>
            <DialogTitle>Record delivery</DialogTitle>
            <DialogDescription>What arrived from {order.supplier_name} against {order.number}. Leave a line at 0 if it did not come.</DialogDescription>
          </DialogHeader>

          <div className="grid gap-3">
            <div className="grid grid-cols-[1fr_6rem_7rem] gap-3 text-xs font-medium text-muted-foreground">
              <span>Item</span><span className="text-right">Still to come</span><span className="text-right">Arrived now</span>
            </div>
            {openLines.map((line) => (
              <div key={line.id} className="grid grid-cols-[1fr_6rem_7rem] items-center gap-3">
                <span className="text-sm">{line.description}</span>
                <span className="text-right text-sm tabular-nums text-muted-foreground">
                  {formatQuantity(stillToCome(line))} {line.unit}
                </span>
                <Input type="number" min="0" step="any" inputMode="decimal" className="text-right"
                       aria-label={`Arrived now: ${line.description}`} value={quantities[line.id] ?? ""}
                       onChange={(e) => { setError(null); setQuantities((q) => ({ ...q, [line.id]: e.target.value })); }} />
              </div>
            ))}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="grid gap-2">
              <Label htmlFor="gr-date">Received on</Label>
              <Input id="gr-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="gr-notes">Notes</Label>
              <Textarea id="gr-notes" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000}
                        placeholder="e.g. 2 sacks damaged" className="min-h-9" />
            </div>
          </div>

          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving}>{saving ? "Saving…" : "Record delivery"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
