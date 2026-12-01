import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type DisputeReason, type SupplierInvoice } from "@/api";
import { REASONS } from "@/components/disputes/format";
import { formatMoney } from "@/components/purchasing/format";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";

// The buyer raises a dispute about a connected supplier's invoice. The suggested claim is the part not payable.
export function RaiseDisputeDialog({ alias, invoice, open, onOpenChange }: {
  alias: string; invoice: SupplierInvoice; open: boolean; onOpenChange: (open: boolean) => void;
}) {
  const navigate = useNavigate();
  const gap = Math.max(Number(invoice.invoice_total) - Number(invoice.payable_total), 0);
  const firstIssue = invoice.lines.find((line) => line.match_status && line.match_status !== "matched")?.match_status;
  const [reason, setReason] = useState<DisputeReason>(firstIssue === "price_over" ? "price" : "short_delivery");
  const [amount, setAmount] = useState(gap > 0 ? gap.toFixed(2) : "");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    if (!(Number(amount) > 0)) return setError("Enter the amount you are claiming.");
    if (!description.trim()) return setError("Describe what went wrong.");
    setSaving(true);
    try {
      const dispute = await api.raiseDispute(alias, {
        supplier_invoice_id: invoice.id, reason, description: description.trim(), claimed_amount: Number(amount).toFixed(2),
      });
      toast.success(`${dispute.number} sent to ${invoice.supplier_name}`);
      navigate(`/c/${alias}/disputes/${dispute.id}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not raise the dispute. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Raise a dispute</DialogTitle>
          <DialogDescription>
            {invoice.supplier_name} sees it straight away and answers with a credit proposal. The invoice ({formatMoney(invoice.invoice_total, invoice.currency)})
            is not paid until it is settled.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <div className="grid gap-2">
            <Label htmlFor="raise-reason">Reason</Label>
            <Select value={reason} onValueChange={(value) => setReason(value as DisputeReason)}>
              <SelectTrigger id="raise-reason" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                {Object.entries(REASONS).map(([key, label]) => <SelectItem key={key} value={key}>{label}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-2">
            <Label htmlFor="raise-amount">Amount claimed</Label>
            <Input id="raise-amount" type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="raise-description">What went wrong</Label>
            <Textarea id="raise-description" value={description} maxLength={2000} onChange={(e) => setDescription(e.target.value)}
                      placeholder="Only 28 of 30 bags arrived" />
          </div>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={saving} onClick={save}>{saving ? "Sending…" : "Raise dispute"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
