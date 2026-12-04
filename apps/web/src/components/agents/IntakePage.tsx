import { Check, FileUp, Inbox, Loader2, Mail, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { toast } from "sonner";

import { agentsApi, ApiError, type IntakeInbox, type IntakeItem, type IntakeKind } from "@/api";
import { formatDate } from "@/components/purchasing/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCompany } from "@/hooks/use-company";

const KIND_LABEL: Record<IntakeKind, string> = {
  sales_order: "Sales order (customer's PO)",
  purchase_order: "Purchase order",
  supplier_invoice: "Supplier invoice",
};
const EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

function contentTypeOf(file: File): string {
  if (file.type) return file.type;
  if (file.name.toLowerCase().endsWith(".xlsx")) return EXCEL;
  return "application/pdf";
}

async function base64Of(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

function StatusBadge({ status }: { status: IntakeItem["status"] }) {
  const label = { pending: "Waiting for approval", approving: "Creating…", approved: "Approved", rejected: "Rejected", failed: "Could not read" }[status];
  const variant = status === "approved" ? "default" : status === "failed" ? "destructive" : status === "pending" ? "secondary" : "outline";
  return <Badge variant={variant}>{label}</Badge>;
}

function summary(item: IntakeItem): string {
  const d = item.draft;
  if (!d) return item.error ?? "—";
  if (item.kind === "supplier_invoice") {
    const read = d.read ?? {};
    return [read.supplier_name, read.supplier_invoice_number && `invoice ${read.supplier_invoice_number}`,
      d.purchase_order_number && `for ${d.purchase_order_number}`].filter(Boolean).join(" · ");
  }
  return [d.partner_name, d.reference && `ref ${d.reference}`].filter(Boolean).join(" · ");
}

export function IntakePage() {
  const { alias = "" } = useParams();
  const company = useCompany(alias);
  const [inbox, setInbox] = useState<IntakeInbox | null>(null);
  const [kind, setKind] = useState<IntakeKind | "">("");
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    agentsApi.inbox(alias).then((data) => {
      setInbox(data);
      setKind((current) => current || data.kinds[0] || "");
    }).catch((failure) => {
      setInbox({ items: [], kinds: [], mailboxes: {}, email_on: false });
      toast.error(failure instanceof ApiError ? failure.message : "Could not load the inbox.");
    });
  }, [alias]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  async function run(label: string, work: () => Promise<string>) {
    setBusy(label);
    try {
      toast.success(await work());
      load();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong.");
      load();
    } finally {
      setBusy(null);
    }
  }

  const checkMail = () => run("mail", async () => {
    const result = await agentsApi.checkMail(alias);
    return result.added || result.failed
      ? `${result.added} new draft${result.added === 1 ? "" : "s"}${result.failed ? `, ${result.failed} could not be read` : ""}.`
      : "No new mail.";
  });

  const uploadFile = (file: File) => run("upload", async () => {
    if (!kind) throw new Error("Choose what the file is");
    const result = await agentsApi.uploadToInbox(alias, kind, file.name, contentTypeOf(file), await base64Of(file));
    return `Read ${file.name}: ${result.added} draft${result.added === 1 ? "" : "s"} waiting for approval.`;
  });

  const decide = (item: IntakeItem, approve: boolean) => run(item.id, async () => {
    const done = await agentsApi.decideInbox(alias, item.id, approve);
    return approve ? `Created ${done.result?.number ?? "it"}.` : "Rejected.";
  });

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const mailboxes = Object.entries(inbox?.mailboxes ?? {});

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-3xl font-semibold tracking-tight">Document inbox</h1>
        <p className="max-w-3xl text-muted-foreground">
          Orders and bills that arrive by email or as a file. The Document agent reads each one, finds the partner,
          products and purchase order, and prepares a draft. Nothing is created until a person with the right role
          approves it, because email can be faked.
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card className="space-y-3 p-4">
          <div className="flex items-center gap-2 font-medium"><Mail className="size-4" aria-hidden="true" /> By email</div>
          {mailboxes.length ? (
            <ul className="space-y-1 text-sm">
              {mailboxes.map(([k, address]) => (
                <li key={k}><span className="font-mono">{address}</span> <span className="text-muted-foreground">→ {KIND_LABEL[k as IntakeKind]}</span></li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted-foreground">Your role has no mailbox; upload files instead.</p>}
          <p className="text-sm text-muted-foreground">PDFs and photos attached to mail sent to these addresses are read here.
            Locally every message lands in Mailpit; on AWS this would be Amazon SES.</p>
          <Button onClick={checkMail} disabled={busy !== null || !inbox?.email_on || !mailboxes.length}>
            {busy === "mail" ? <Loader2 className="animate-spin" /> : <Inbox />} Check email
          </Button>
        </Card>

        <Card className="space-y-3 p-4">
          <div className="flex items-center gap-2 font-medium"><FileUp className="size-4" aria-hidden="true" /> Upload a file</div>
          <label className="block space-y-1 text-sm">
            <span>The file is a</span>
            <select className="w-full rounded-md border bg-background px-3 py-2" value={kind}
                    onChange={(e) => setKind(e.target.value as IntakeKind)} aria-label="Kind of document">
              {(inbox?.kinds ?? []).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
          </label>
          <p className="text-sm text-muted-foreground">
            PDF (or a photo with the cloud model) for one document. Excel (.xlsx) for a list of orders, one row per
            line, with columns: customer or supplier, reference, sku, description, quantity, unit, unit_price.
          </p>
          <Button asChild variant="outline" disabled={busy !== null || !kind}>
            <label className="cursor-pointer">
              {busy === "upload" ? <Loader2 className="animate-spin" /> : <FileUp />} {busy === "upload" ? "Reading…" : "Choose a file"}
              <input type="file" className="sr-only" aria-label="File to read"
                     accept={`application/pdf,image/png,image/jpeg,image/webp,${kind === "supplier_invoice" ? "" : `.xlsx,${EXCEL}`}`}
                     disabled={busy !== null || !kind}
                     onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) uploadFile(f); }} />
            </label>
          </Button>
        </Card>
      </div>

      <Card className="py-0">
        {inbox === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : inbox.items.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <Inbox className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">Nothing in the inbox</p>
            <p>Check email or upload a file to start.</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Received</TableHead>
                <TableHead>From</TableHead>
                <TableHead>Becomes</TableHead>
                <TableHead>What the agent read</TableHead>
                <TableHead>Lines</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="pr-4 text-right">Decision</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {inbox.items.map((item) => (
                <TableRow key={item.id} className="align-top">
                  <TableCell className="pl-4 tabular-nums">{formatDate(item.created_at)}</TableCell>
                  <TableCell className="max-w-48">
                    <div className="truncate">{item.source === "email" ? item.sender : "Upload"}</div>
                    <div className="truncate text-xs text-muted-foreground">{item.filename}</div>
                  </TableCell>
                  <TableCell>{KIND_LABEL[item.kind]}</TableCell>
                  <TableCell className="max-w-md">
                    <div>{summary(item)}</div>
                    {item.model && <div className="text-xs text-muted-foreground">Read by {item.model}</div>}
                    {(item.draft?.warnings ?? []).map((w) => <div key={w} className="text-xs text-amber-700">{w}</div>)}
                    {item.error && item.status !== "failed" && <div className="text-xs text-destructive">{item.error}</div>}
                  </TableCell>
                  <TableCell className="text-sm">
                    {(item.draft?.lines ?? []).map((l, i) => (
                      <div key={i} className="whitespace-nowrap">{l.quantity} × {l.po_description ?? l.description} @ {l.unit_price}</div>
                    ))}
                  </TableCell>
                  <TableCell><StatusBadge status={item.status} /></TableCell>
                  <TableCell className="pr-4 text-right">
                    {item.status === "pending" ? (
                      <div className="flex justify-end gap-2">
                        <Button size="sm" onClick={() => decide(item, true)} disabled={busy !== null}>
                          {busy === item.id ? <Loader2 className="animate-spin" /> : <Check />} Approve
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => decide(item, false)} disabled={busy !== null}>
                          <X /> Reject
                        </Button>
                      </div>
                    ) : item.result ? (
                      <Link className="font-medium hover:underline" to={`/c/${alias}/${item.result.path}`}>{item.result.number ?? "Open"}</Link>
                    ) : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
