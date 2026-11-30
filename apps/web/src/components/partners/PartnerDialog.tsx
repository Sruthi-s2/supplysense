import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type Partner, type PartnerInput } from "@/api";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const EMPTY: PartnerInput = {
  name: "", is_customer: true, is_supplier: false, contact_email: null, payment_terms_days: 30, credit_limit: null,
};

// Add an offline partner, or edit any partner's details.
export function PartnerDialog({
  alias, partner, open, onOpenChange, onSaved,
}: {
  alias: string;
  partner: Partner | null; // null = add a new one
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState<PartnerInput>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setForm(partner ? {
      name: partner.name, is_customer: partner.is_customer, is_supplier: partner.is_supplier,
      contact_email: partner.contact_email, payment_terms_days: partner.payment_terms_days, credit_limit: partner.credit_limit,
    } : EMPTY);
  }, [open, partner]);

  const set = <K extends keyof PartnerInput>(key: K, value: PartnerInput[K]) => {
    setError(null);
    setForm((current) => ({ ...current, [key]: value }));
  };

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim()) return setError("Enter the partner's name.");
    if (!form.is_customer && !form.is_supplier) return setError("Choose customer, supplier, or both.");
    setSaving(true);
    try {
      const data = { ...form, name: form.name.trim(), contact_email: form.contact_email?.trim() || null,
                     credit_limit: form.credit_limit?.trim() || null };
      if (partner) await api.updatePartner(alias, partner.id, data);
      else await api.addPartner(alias, data);
      toast.success(partner ? "Partner updated" : `${data.name} added`);
      onOpenChange(false);
      onSaved();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not save. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={submit} className="grid gap-5">
          <DialogHeader>
            <DialogTitle>{partner ? "Edit partner" : "Add partner"}</DialogTitle>
            <DialogDescription>
              {partner ? "Change this partner's details." : "A business that is not on SupplySense. You record its documents yourself."}
            </DialogDescription>
          </DialogHeader>

          <div className="grid gap-2">
            <Label htmlFor="partner-name">Name</Label>
            <Input id="partner-name" value={form.name} onChange={(e) => set("name", e.target.value)}
                   placeholder="Highland Coffee Growers" autoFocus />
          </div>

          <fieldset className="grid gap-2">
            <legend className="mb-2 text-sm font-medium">This business is your</legend>
            <div className="flex gap-6">
              <Label className="font-normal">
                <Checkbox checked={form.is_customer} onCheckedChange={(v) => set("is_customer", v === true)} /> Customer
              </Label>
              <Label className="font-normal">
                <Checkbox checked={form.is_supplier} onCheckedChange={(v) => set("is_supplier", v === true)} /> Supplier
              </Label>
            </div>
          </fieldset>

          <div className="grid gap-2">
            <Label htmlFor="partner-email">Contact email</Label>
            <Input id="partner-email" type="email" value={form.contact_email ?? ""}
                   onChange={(e) => set("contact_email", e.target.value)} placeholder="accounts@example.com" />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div className="grid gap-2">
              <Label htmlFor="partner-terms">Payment terms (days)</Label>
              <Input id="partner-terms" type="number" min={0} max={365} value={form.payment_terms_days}
                     onChange={(e) => set("payment_terms_days", Number(e.target.value))} />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="partner-credit">Credit limit (USD)</Label>
              <Input id="partner-credit" inputMode="decimal" value={form.credit_limit ?? ""}
                     onChange={(e) => set("credit_limit", e.target.value)} placeholder="Optional" />
            </div>
          </div>

          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving}>{saving ? "Saving…" : partner ? "Save changes" : "Add partner"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
