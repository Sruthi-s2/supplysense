import { ArrowLeft, Ban, Check, HandCoins, MessageSquare, ShieldAlert, X } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type Dispute, type DisputeEvent } from "@/api";
import { BUYER_ROLES, DisputeStatusBadge, REASONS, SELLER_ROLES } from "@/components/disputes/format";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { Fact } from "@/components/sales/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useCompany } from "@/hooks/use-company";
import { cn } from "@/lib/utils";

type Action = "propose" | "accept" | "decline" | "withdraw" | "escalate" | "comments";

const DIALOGS: Record<Action, { title: string; button: string; needsMessage: boolean; done: string }> = {
  propose: { title: "Propose a credit", button: "Send proposal", needsMessage: true, done: "Proposal sent" },
  accept: { title: "Accept the proposal", button: "Accept", needsMessage: false, done: "Resolved — the credit is on both invoices" },
  decline: { title: "Decline the proposal", button: "Decline", needsMessage: true, done: "Declined — back to the seller" },
  withdraw: { title: "Withdraw the dispute", button: "Withdraw", needsMessage: false, done: "Dispute withdrawn" },
  escalate: { title: "Escalate to the owners", button: "Escalate", needsMessage: false, done: "Escalated to the owners" },
  comments: { title: "Add a comment", button: "Add comment", needsMessage: true, done: "Comment added" },
};

const EVENT_TEXT: Record<DisputeEvent["kind"], string> = {
  raised: "raised the dispute", comment: "commented", proposal: "proposed a credit", accepted: "accepted",
  declined: "declined the proposal", escalated: "escalated it to the owners", withdrawn: "withdrew the dispute",
};

export function DisputeDetail() {
  const { alias = "", id = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [dispute, setDispute] = useState<Dispute | null>(null);
  const [missing, setMissing] = useState(false);
  const [dialog, setDialog] = useState<Action | null>(null);
  const [message, setMessage] = useState("");
  const [credit, setCredit] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setDispute(await api.dispute(alias, id));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) setMissing(true);
      else toast.error(failure instanceof ApiError ? failure.message : "Could not load the dispute.");
    }
  }, [alias, id]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  if (missing) return <p className="text-muted-foreground">This dispute does not exist, or is not between your company and a partner.</p>;
  if (company.kind === "loading" || dispute === null) return <Skeleton className="h-96" />;

  const buyer = dispute.side === "buyer";
  const owner = company.canManage("owner", "admin");
  const canAct = company.canManage(...(buyer ? BUYER_ROLES : SELLER_ROLES)) && (!dispute.escalated || owner);
  const inProgress = dispute.status === "open" || dispute.status === "proposed";
  const money = (value: string | null) => (value === null ? "—" : formatMoney(value, dispute.currency));
  const invoicePath = buyer ? `/c/${alias}/supplier-invoices/${dispute.invoice_id}` : `/c/${alias}/customer-invoices/${dispute.invoice_id}`;

  function openDialog(action: Action) {
    setMessage("");
    setCredit(action === "propose" ? dispute!.claimed_amount : "");
    setDialog(action);
  }

  async function submit() {
    if (!dialog) return;
    setBusy(true);
    try {
      const body = dialog === "propose" ? { credit, message: message.trim() } : { message: message.trim() || null };
      setDispute(await api.disputeAction(alias, id, dialog, body));
      toast.success(DIALOGS[dialog].done);
      setDialog(null);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const overLimit = dialog === "propose" && Number(credit) > Number(dispute.credit_note_limit) && !owner;
  const disabled = busy || (dialog !== null && DIALOGS[dialog].needsMessage && !message.trim()) ||
    (dialog === "propose" && (credit === "" || Number(credit) < 0));

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="space-y-1">
        <Button variant="link" className="h-auto px-0 text-muted-foreground" onClick={() => navigate(`/c/${alias}/disputes`)}>
          <ArrowLeft aria-hidden="true" /> Disputes
        </Button>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-3xl font-semibold tracking-tight">{dispute.number}</h1>
            <DisputeStatusBadge status={dispute.status} escalated={dispute.escalated} />
          </div>
          {inProgress && (
            <div className="flex flex-wrap gap-2">
              {canAct && !buyer && dispute.status === "open" && (
                <Button onClick={() => openDialog("propose")}><HandCoins aria-hidden="true" /> Propose a credit</Button>
              )}
              {canAct && buyer && dispute.status === "proposed" && (
                <>
                  <Button variant="outline" onClick={() => openDialog("decline")}><X aria-hidden="true" /> Decline</Button>
                  <Button onClick={() => openDialog("accept")}><Check aria-hidden="true" /> Accept {money(dispute.proposed_credit)}</Button>
                </>
              )}
              {company.canManage(...(buyer ? BUYER_ROLES : SELLER_ROLES)) && (
                <Button variant="outline" onClick={() => openDialog("comments")}><MessageSquare aria-hidden="true" /> Comment</Button>
              )}
              {canAct && !dispute.escalated && (
                <Button variant="outline" onClick={() => openDialog("escalate")}><ShieldAlert aria-hidden="true" /> Escalate</Button>
              )}
              {canAct && buyer && (
                <Button variant="ghost" className="text-destructive" onClick={() => openDialog("withdraw")}><Ban aria-hidden="true" /> Withdraw</Button>
              )}
            </div>
          )}
        </div>
      </div>

      {inProgress && (
        <Card className={cn(dispute.escalated ? "border-red-600/30 bg-red-500/5" : "border-sky-600/30 bg-sky-500/5")}>
          <CardContent className="text-sm">
            {dispute.waiting_for === (buyer ? "buyer" : "seller")
              ? buyer ? `${dispute.seller_name} offers a credit of ${money(dispute.proposed_credit)}. Accept it to settle the dispute, or decline and explain why.`
                      : `${dispute.buyer_name} is waiting for your answer: propose a credit, or 0 with your explanation.`
              : `Waiting for ${dispute.other_company}.`}
            {dispute.escalated && " This dispute was escalated: only owners and admins on each side can decide it now."}
            {buyer && " The invoice cannot be paid until the dispute is settled."}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Fact label="Buyer" value={dispute.buyer_name} />
          <Fact label="Seller" value={dispute.seller_name} />
          <div className="space-y-1">
            <p className="text-xs font-medium text-muted-foreground uppercase">Our invoice</p>
            <Button variant="link" className="h-auto p-0" onClick={() => navigate(invoicePath)}>{dispute.invoice_number}</Button>
          </div>
          <Fact label="Purchase order" value={dispute.purchase_order_number} />
          <Fact label="Reason" value={REASONS[dispute.reason]} />
          <Fact label="Invoice total" value={money(dispute.invoice_total)} />
          <Fact label="Claimed" value={money(dispute.claimed_amount)} />
          <Fact label={dispute.agreed_credit ? "Agreed credit" : "Offered credit"} value={money(dispute.agreed_credit ?? dispute.proposed_credit)} />
          <div className="sm:col-span-2 lg:col-span-4"><Fact label="What happened" value={dispute.description} /></div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>History</CardTitle></CardHeader>
        <CardContent>
          <ol className="space-y-4">
            {dispute.events.map((event) => {
              const ours = event.side === dispute.side;
              return (
                <li key={event.id} className={cn("flex", ours ? "justify-end" : "justify-start")}>
                  <div className={cn("max-w-[80%] rounded-lg border p-3 text-sm", ours ? "bg-primary/5" : "bg-muted/40")}>
                    <p className="text-xs text-muted-foreground">
                      <span className="font-medium text-foreground">{event.user_name ?? "Someone"}</span>
                      {" "}({event.side === "buyer" ? dispute.buyer_name : dispute.seller_name}) {EVENT_TEXT[event.kind]}
                      {event.amount !== null && event.kind !== "raised" && <> · <span className="font-medium text-foreground">{money(event.amount)}</span></>}
                      {" · "}{formatDate(event.created_at)}
                    </p>
                    {event.message && <p className="mt-1 whitespace-pre-line">{event.message}</p>}
                  </div>
                </li>
              );
            })}
          </ol>
        </CardContent>
      </Card>

      <Dialog open={dialog !== null} onOpenChange={(open) => !open && setDialog(null)}>
        <DialogContent className="sm:max-w-md">
          {dialog && (
            <>
              <DialogHeader>
                <DialogTitle>{DIALOGS[dialog].title}</DialogTitle>
                <DialogDescription>{describe(dialog, dispute, money)}</DialogDescription>
              </DialogHeader>
              {dialog === "propose" && (
                <Field id="dispute-credit" label="Credit">
                  <Input id="dispute-credit" type="number" min="0" step="0.01" value={credit} onChange={(e) => setCredit(e.target.value)} />
                  {overLimit && (
                    <p className="text-xs text-destructive">Above your {money(dispute.credit_note_limit)} credit-note limit: an owner or admin must propose it.</p>
                  )}
                </Field>
              )}
              <Field id="dispute-message" label={DIALOGS[dialog].needsMessage ? "Message" : "Message (optional)"}>
                <Textarea id="dispute-message" value={message} maxLength={2000} onChange={(e) => setMessage(e.target.value)} />
              </Field>
              <DialogFooter>
                <Button variant="outline" onClick={() => setDialog(null)}>Cancel</Button>
                <Button disabled={disabled || overLimit} variant={dialog === "withdraw" ? "destructive" : "default"} onClick={submit}>
                  {DIALOGS[dialog].button}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function describe(action: Action, dispute: Dispute, money: (v: string | null) => string): string {
  switch (action) {
    case "propose": return `${dispute.buyer_name} claims ${money(dispute.claimed_amount)}. Offer what you agree to — 0 if you do not agree — and explain.`;
    case "accept": return `A credit note of ${money(dispute.proposed_credit)} is written on ${dispute.seller_name}'s invoice and you owe that much less.`;
    case "decline": return `Tell ${dispute.seller_name} why. The dispute goes back to them.`;
    case "withdraw": return "The dispute is closed with no credit. You can raise a new one later.";
    case "escalate": return "From now on only owners and admins on each side can decide this dispute.";
    default: return `Both companies see every comment.`;
  }
}

function Field({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  return <div className="grid gap-2"><Label htmlFor={id}>{label}</Label>{children}</div>;
}
