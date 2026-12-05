import { Copy, KeyRound, Plug } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type ApiCall, type ApiKey, type ApiKeyCreated, type Partner } from "@/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const date = (value: string) => new Date(value).toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" });
const dateTime = (value: string) => new Date(value).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });

// For a partner that is not on SupplySense but has its own system: a key that lets that system send orders
// (customer) or invoices (supplier). Everything it sends waits for a person to approve.
export function ApiAccessDialog({ alias, partner, onOpenChange }: {
  alias: string; partner: Partner | null; onOpenChange: (open: boolean) => void;
}) {
  const [keys, setKeys] = useState<ApiKey[] | null>(null);
  const [calls, setCalls] = useState<ApiCall[]>([]);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!partner) return;
    try {
      const [list, recent] = await Promise.all([api.apiKeys(alias, partner.id), api.apiCalls(alias, partner.id)]);
      setKeys(list);
      setCalls(recent);
    } catch (failure) {
      setKeys([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load the API access.");
    }
  }, [alias, partner]);

  useEffect(() => {
    setCreated(null);
    setKeys(null);
    load();
  }, [load]);

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await action();
      toast.success(done);
      await load();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const active = keys?.find((k) => k.active) ?? null;
  const endpoint = `${window.location.origin}/partner-api/v1`;
  const what = [partner?.is_customer && "send orders", partner?.is_supplier && "send invoices"].filter(Boolean).join(" and ");

  return (
    <Dialog open={partner !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><Plug className="size-4" aria-hidden="true" /> API access for {partner?.name}</DialogTitle>
          <DialogDescription>
            Lets {partner?.name}'s own system {what || "read the status of what it sent"} to you. Everything it sends
            waits for a person here to approve.
          </DialogDescription>
        </DialogHeader>
        <p className="-mt-2 text-xs">
          <a href="/partner-portal" target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">
            Open the partner demo page ↗
          </a>{" "}
          <span className="text-muted-foreground">to send something as {partner?.name}'s system.</span>
        </p>

        {created && (
          <div role="alert" className="grid gap-2 rounded-lg border border-amber-600/40 bg-amber-500/10 p-3 text-sm">
            <p className="font-medium">Copy this key now. It is shown only once.</p>
            <div className="flex items-center gap-2">
              <code className="min-w-0 flex-1 truncate rounded bg-background px-2 py-1 text-xs" aria-label="New API key">{created.key}</code>
              <Button size="icon" variant="outline" aria-label="Copy key" onClick={() => {
                navigator.clipboard?.writeText(created.key).then(() => toast.success("Key copied"), () => undefined);
              }}><Copy aria-hidden="true" /></Button>
            </div>
            <p className="text-xs text-muted-foreground">Give it to {partner?.name} privately (not by plain email). Their system sends it in the <code>X-API-Key</code> header to <code>{endpoint}</code>.</p>

          </div>
        )}

        <div className="grid gap-3 text-sm">
          {keys === null ? (
            <p className="text-muted-foreground">Loading…</p>
          ) : active ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3">
              <div className="grid gap-0.5">
                <p className="flex items-center gap-2 font-medium"><KeyRound className="size-4" aria-hidden="true" /> Key ssk_{active.prefix}_…</p>
                <p className="text-xs text-muted-foreground">
                  Can: {active.scopes.join(", ")} · expires {date(active.expires_at)} · {active.last_used_at ? `last used ${dateTime(active.last_used_at)}` : "not used yet"}
                </p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={busy}
                        onClick={() => run(async () => setCreated(await api.createApiKey(alias, partner!.id)), "New key made; the old one stopped working")}>
                  Replace key
                </Button>
                <Button size="sm" variant="ghost" disabled={busy}
                        onClick={() => run(async () => { await api.revokeApiKey(alias, partner!.id, active.id); setCreated(null); }, "Key revoked")}>
                  Revoke
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed p-3">
              <p className="text-muted-foreground">No active key. {partner?.name}'s system cannot send anything yet.</p>
              <Button size="sm" disabled={busy}
                      onClick={() => run(async () => setCreated(await api.createApiKey(alias, partner!.id)), "Key made")}>
                Create key
              </Button>
            </div>
          )}

          {calls.length > 0 && (
            <div className="grid gap-1">
              <p className="text-xs font-medium text-muted-foreground">Recent calls</p>
              <ul className="grid gap-1 text-xs">
                {calls.slice(0, 5).map((call, index) => (
                  <li key={index} className="flex justify-between gap-2 tabular-nums">
                    <span>{call.method} {call.path.replace("/partner-api/v1", "")}</span>
                    <span className={call.status_code < 400 ? "text-emerald-700 dark:text-emerald-400" : "text-amber-700 dark:text-amber-400"}>
                      {call.status_code} · {dateTime(call.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
