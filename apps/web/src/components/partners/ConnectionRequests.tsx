import { BellRing, CheckCircle2, Send, X, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type ConnectionRequest } from "@/api";
import { RoleBadges } from "@/components/partners/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

// Fired after a request is answered, so the Partners menu badge refreshes at once.
export const CONNECTIONS_CHANGED = "supplysense:connections-changed";

const RECENT_DAYS = 7;
const DISMISSED_KEY = "supplysense.dismissedConnectionAnswers";

function readDismissed(): string[] {
  try {
    return JSON.parse(localStorage.getItem(DISMISSED_KEY) ?? "[]") as string[];
  } catch {
    return [];
  }
}

function saveDismissed(ids: string[]) {
  try {
    localStorage.setItem(DISMISSED_KEY, JSON.stringify(ids.slice(-50)));
  } catch {
    // Storage can be unavailable (private mode); the banner then simply comes back next visit.
  }
}

// Answers to our own requests from the last week, until someone closes them.
function recentAnswers(requests: ConnectionRequest[], dismissed: string[]) {
  const since = Date.now() - RECENT_DAYS * 24 * 60 * 60 * 1000;
  return requests.filter((r) =>
    r.direction === "outgoing" && (r.status === "accepted" || r.status === "declined") &&
    !!r.responded_at && new Date(r.responded_at).getTime() >= since && !dismissed.includes(r.id));
}

// Received requests show as a banner with Accept / Decline (owner or admin); sent ones can be withdrawn;
// answers to our requests show as a banner until closed.
export function ConnectionRequests({ alias, requests, canManage, onChanged }: {
  alias: string; requests: ConnectionRequest[]; canManage: boolean; onChanged: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [dismissed, setDismissed] = useState<string[]>(readDismissed);
  const incoming = requests.filter((r) => r.status === "pending" && r.direction === "incoming");
  const outgoing = requests.filter((r) => r.status === "pending" && r.direction === "outgoing");
  const answers = recentAnswers(requests, dismissed);
  if (incoming.length === 0 && outgoing.length === 0 && answers.length === 0) return null;

  async function answer(request: ConnectionRequest, action: "accept" | "decline" | "cancel") {
    setBusy(request.id);
    try {
      await api.answer(alias, request.id, action);
      const name = request.other_company.name;
      toast.success(action === "accept" ? `Connected with ${name}` : action === "decline" ? `Declined ${name}` : "Request withdrawn");
      window.dispatchEvent(new Event(CONNECTIONS_CHANGED));
      onChanged();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(null);
    }
  }

  function dismiss(id: string) {
    const next = [...dismissed, id];
    setDismissed(next);
    saveDismissed(next);
  }

  return (
    <div className="grid gap-3">
      {incoming.map((request) => (
        <section
          key={request.id}
          aria-label={`Connection request from ${request.other_company.name}`}
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-primary/40 bg-primary/5 p-4"
        >
          <div className="flex items-start gap-3">
            <BellRing className="mt-0.5 size-5 text-primary" aria-hidden="true" />
            <div className="grid gap-1">
              <p className="font-medium">{request.other_company.name} wants to connect with you</p>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                Would be your <RoleBadges customer={request.other_is_customer} supplier={request.other_is_supplier} />
              </div>
              {request.message && <p className="text-sm text-muted-foreground">"{request.message}"</p>}
              {!canManage && <p className="text-xs text-muted-foreground">An owner or admin of your company can answer.</p>}
            </div>
          </div>
          {canManage && (
            <div className="flex gap-2">
              <Button size="sm" variant="outline" disabled={busy === request.id} onClick={() => answer(request, "decline")}>Decline</Button>
              <Button size="sm" disabled={busy === request.id} onClick={() => answer(request, "accept")}>Accept</Button>
            </div>
          )}
        </section>
      ))}

      {answers.map((request) => {
        const accepted = request.status === "accepted";
        const Icon = accepted ? CheckCircle2 : XCircle;
        return (
          <section
            key={request.id}
            aria-label={`Answer from ${request.other_company.name}`}
            className="flex items-center justify-between gap-3 rounded-lg border bg-muted/40 p-4"
          >
            <p className="flex items-center gap-2 text-sm">
              <Icon className={accepted ? "size-5 text-green-600" : "size-5 text-muted-foreground"} aria-hidden="true" />
              {accepted
                ? `${request.other_company.name} accepted your request. You are now connected.`
                : `${request.other_company.name} declined your request.`}
            </p>
            <Button size="icon" variant="ghost" aria-label="Close" onClick={() => dismiss(request.id)}>
              <X className="size-4" aria-hidden="true" />
            </Button>
          </section>
        );
      })}

      {outgoing.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Send className="size-4" aria-hidden="true" /> Waiting for an answer</CardTitle>
            <CardDescription>Requests you sent that the other company has not answered yet.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            {outgoing.map((request) => (
              <div key={request.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3">
                <p className="font-medium">{request.other_company.name}</p>
                {canManage && (
                  <Button size="sm" variant="ghost" disabled={busy === request.id} onClick={() => answer(request, "cancel")}>
                    Withdraw
                  </Button>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
