import { CheckCircle2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type CompanyCard } from "@/api";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

// Ask another SupplySense company to connect: find it by SupplySense ID, confirm the name, send.
export function ConnectDialog({ alias, open, onOpenChange, onSent }: {
  alias: string; open: boolean; onOpenChange: (open: boolean) => void; onSent: () => void;
}) {
  const [other, setOther] = useState("");
  const [found, setFound] = useState<CompanyCard | null>(null);
  const [customer, setCustomer] = useState(true);
  const [supplier, setSupplier] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setOther(""); setFound(null); setCustomer(true); setSupplier(false); setMessage(""); setError(null);
    }
  }, [open]);

  async function lookUp() {
    const id = other.trim().toLowerCase();
    if (!id) return setError("Enter their SupplySense ID.");
    setBusy(true);
    try {
      setFound(await api.findCompany(alias, id));
      setError(null);
    } catch (failure) {
      setFound(null);
      setError(failure instanceof ApiError && failure.status === 404 ? "No company with this SupplySense ID." : "Could not look it up. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!found) return lookUp();
    if (!customer && !supplier) return setError("Choose customer, supplier, or both.");
    setBusy(true);
    try {
      await api.connect(alias, { to_alias: found.alias, as_customer: customer, as_supplier: supplier,
                                 message: message.trim() || null });
      toast.success(`Request sent to ${found.name}`);
      onOpenChange(false);
      onSent();
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Could not send the request. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <form onSubmit={submit} className="grid gap-5">
          <DialogHeader>
            <DialogTitle>Connect a company</DialogTitle>
            <DialogDescription>
              For a business that also uses SupplySense. Once they accept, orders and invoices go straight to them.
            </DialogDescription>
          </DialogHeader>

          <div className="grid gap-2">
            <Label htmlFor="connect-id">Their SupplySense ID</Label>
            <div className="flex gap-2">
              <Input id="connect-id" value={other} placeholder="corner-cup" autoFocus
                     onChange={(e) => { setOther(e.target.value); setFound(null); setError(null); }} />
              <Button type="button" variant="outline" onClick={lookUp} disabled={busy}>Find</Button>
            </div>
            <p className="text-xs text-muted-foreground">Ask them for it: it appears in their SupplySense address.</p>
          </div>

          {found && (
            <>
              <div className="flex items-center gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-sm">
                <CheckCircle2 className="size-4 text-emerald-600" aria-hidden="true" />
                <span className="font-medium">{found.name}</span>
              </div>
              <fieldset className="grid gap-2">
                <legend className="mb-2 text-sm font-medium">{found.name} is your</legend>
                <div className="flex gap-6">
                  <Label className="font-normal">
                    <Checkbox checked={customer} onCheckedChange={(v) => { setCustomer(v === true); setError(null); }} /> Customer
                  </Label>
                  <Label className="font-normal">
                    <Checkbox checked={supplier} onCheckedChange={(v) => { setSupplier(v === true); setError(null); }} /> Supplier
                  </Label>
                </div>
              </fieldset>
              <div className="grid gap-2">
                <Label htmlFor="connect-message">Message (optional)</Label>
                <Input id="connect-message" value={message} maxLength={500} onChange={(e) => setMessage(e.target.value)}
                       placeholder="Let's send orders through SupplySense" />
              </div>
            </>
          )}

          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={busy}>{found ? "Send request" : "Find company"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
