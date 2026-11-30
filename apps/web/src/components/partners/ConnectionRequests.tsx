import { Inbox, Send } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ApiError, api, type ConnectionRequest } from "@/api";
import { RoleBadges } from "@/components/partners/badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

// Pending requests: received ones can be accepted or declined, sent ones withdrawn (owner or admin).
export function ConnectionRequests({ alias, requests, canManage, onChanged }: {
  alias: string; requests: ConnectionRequest[]; canManage: boolean; onChanged: () => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const incoming = requests.filter((r) => r.status === "pending" && r.direction === "incoming");
  const outgoing = requests.filter((r) => r.status === "pending" && r.direction === "outgoing");
  if (incoming.length === 0 && outgoing.length === 0) return null;

  async function answer(request: ConnectionRequest, action: "accept" | "decline" | "cancel") {
    setBusy(request.id);
    try {
      await api.answer(alias, request.id, action);
      const name = request.other_company.name;
      toast.success(action === "accept" ? `Connected with ${name}` : action === "decline" ? `Declined ${name}` : "Request withdrawn");
      onChanged();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Something went wrong. Try again.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {incoming.length > 0 && (
        <Card className="border-primary/30">
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Inbox className="size-4" aria-hidden="true" /> Requests for you</CardTitle>
            <CardDescription>Companies that want to connect with you on SupplySense.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3">
            {incoming.map((request) => (
              <div key={request.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3">
                <div className="grid gap-1">
                  <p className="font-medium">{request.other_company.name}</p>
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    Would be your <RoleBadges customer={request.other_is_customer} supplier={request.other_is_supplier} />
                  </div>
                  {request.message && <p className="text-sm text-muted-foreground">"{request.message}"</p>}
                </div>
                {canManage && (
                  <div className="flex gap-2">
                    <Button size="sm" variant="outline" disabled={busy === request.id} onClick={() => answer(request, "decline")}>Decline</Button>
                    <Button size="sm" disabled={busy === request.id} onClick={() => answer(request, "accept")}>Accept</Button>
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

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
