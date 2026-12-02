import { Bot, Check, Inbox, Loader2, Play, RefreshCw, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router";
import { toast } from "sonner";

import {
  type AgentWorkflows,
  agentsApi,
  ApiError,
  type RunStatus,
  type StudioRun,
  type StudioRunDetail,
} from "@/api";
import { AGENT_NAMES, StepsTrace } from "@/components/agents/AgentsPanel";
import { AgentAvatar, AgentTeam } from "@/components/agents/agentStyle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const STATUS: Record<RunStatus, { label: string; variant: "default" | "secondary" | "destructive" | "outline" }> = {
  waiting: { label: "Waiting for approval", variant: "default" },
  done: { label: "Done", variant: "secondary" },
  failed: { label: "Failed", variant: "destructive" },
};

function when(value: string) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function failureText(failure: unknown) {
  return failure instanceof ApiError ? failure.message : "The agents are not reachable.";
}

// Agent Studio: the approvals inbox, the scheduled workflows, and the history of every run with its trace.
export function StudioPage() {
  const { alias = "" } = useParams();
  const [runs, setRuns] = useState<StudioRun[] | null>(null);
  const [waiting, setWaiting] = useState<StudioRunDetail[]>([]);
  const [workflows, setWorkflows] = useState<AgentWorkflows | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openRun, setOpenRun] = useState<StudioRunDetail | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [all, flows] = await Promise.all([agentsApi.runs(alias), agentsApi.workflows(alias)]);
      setRuns(all);
      setWorkflows(flows);
      setWaiting(await Promise.all(all.filter((r) => r.status === "waiting").map((r) => agentsApi.run(alias, r.id))));
      setError(null);
    } catch (failure) {
      setError(failureText(failure));
    }
  }, [alias]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(run: StudioRunDetail, approved: boolean) {
    setBusy(run.id);
    try {
      const result = await agentsApi.decide(alias, run.id, approved);
      toast.success(result.status === "waiting" ? "Done. The agent asks for one more approval." : approved ? "Approved and done." : "Rejected.");
      await load();
    } catch (failure) {
      toast.error(failureText(failure));
    } finally {
      setBusy(null);
    }
  }

  async function save(key: string, enabled: boolean, runAt: string) {
    try {
      setWorkflows(await agentsApi.saveWorkflow(alias, key, enabled, runAt));
    } catch (failure) {
      toast.error(failureText(failure));
    }
  }

  async function runNow(key: string) {
    setBusy(key);
    try {
      const result = await agentsApi.runWorkflow(alias, key);
      toast.success(result.status === "waiting" ? "The workflow is waiting for an approval in the inbox." : "The workflow finished.");
      await load();
    } catch (failure) {
      toast.error(failureText(failure));
    } finally {
      setBusy(null);
    }
  }

  async function show(id: string) {
    try {
      setOpenRun(await agentsApi.run(alias, id));
    } catch (failure) {
      toast.error(failureText(failure));
    }
  }

  return (
    <div className="space-y-6">
      <section className="relative overflow-hidden rounded-2xl border bg-gradient-to-br from-primary/15 via-primary/5 to-transparent p-6 sm:p-8">
        <div className="pointer-events-none absolute -right-16 -top-20 size-72 rounded-full bg-primary/20 blur-3xl" aria-hidden="true" />
        <div className="relative space-y-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div className="space-y-2">
              <h1 className="flex items-center gap-2 text-3xl font-semibold tracking-tight sm:text-4xl">
                <Bot className="size-8 text-primary" aria-hidden="true" /> Agent Studio
              </h1>
              <p className="max-w-3xl text-muted-foreground">
                A supervisor hands work to specialist agents. Workflows run them every day; anything they want to change
                waits here until a person approves it, and every step is recorded.
              </p>
            </div>
            <div className="flex items-center gap-3">
              <div className="rounded-xl border bg-background/70 px-4 py-2 text-center backdrop-blur">
                <p className="text-2xl font-semibold tabular-nums">{waiting.length}</p>
                <p className="text-xs text-muted-foreground">waiting</p>
              </div>
              <div className="rounded-xl border bg-background/70 px-4 py-2 text-center backdrop-blur">
                <p className="text-2xl font-semibold tabular-nums">{workflows?.workflows.filter((w) => w.enabled).length ?? "—"}</p>
                <p className="text-xs text-muted-foreground">workflows on</p>
              </div>
              <div className="rounded-xl border bg-background/70 px-4 py-2 text-center backdrop-blur">
                <p className="text-2xl font-semibold tabular-nums">{runs?.length ?? "—"}</p>
                <p className="text-xs text-muted-foreground">runs</p>
              </div>
              <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                <RefreshCw aria-hidden="true" />
              </Button>
            </div>
          </div>
          <AgentTeam routines={Object.fromEntries((workflows?.workflows ?? []).map((w) => [w.agent, { name: w.name, run_at: w.run_at, enabled: w.enabled }]))} />
        </div>
      </section>

      {error && <p className="text-destructive">{error}</p>}
      {!runs && !error && <Skeleton className="h-64" />}

      {runs && workflows && (
        <Tabs defaultValue="inbox">
          <TabsList>
            <TabsTrigger value="inbox">
              <Inbox aria-hidden="true" /> Approvals{waiting.length > 0 ? ` (${waiting.length})` : ""}
            </TabsTrigger>
            <TabsTrigger value="workflows">Workflows</TabsTrigger>
            <TabsTrigger value="history">Run history</TabsTrigger>
          </TabsList>

          <TabsContent value="inbox" className="space-y-3 pt-4">
            {waiting.length === 0 && <p className="text-muted-foreground">Nothing is waiting for approval.</p>}
            {waiting.map((run) => run.approval && (
              <Card key={run.id} className="space-y-2 p-4" role="group" aria-label={run.approval.title}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm text-muted-foreground">
                    {run.kind === "workflow" ? `Workflow: ${run.title}` : `Your conversation: ${run.title}`} · {when(run.updated_at)}
                  </p>
                  <Button variant="link" size="sm" onClick={() => setOpenRun(run)}>See how the agents got here</Button>
                </div>
                <p className="flex items-center gap-2 text-xs text-muted-foreground">
                  <AgentAvatar agent={Object.keys(AGENT_NAMES).find((k) => AGENT_NAMES[k] === run.approval!.agent) ?? "supervisor"} size="sm" />
                  {run.approval.agent} asks for approval
                </p>
                <p className="font-medium">{run.approval.title}</p>
                <p className="text-muted-foreground">{run.approval.summary}</p>
                <div className="flex gap-2 pt-1">
                  <Button size="sm" disabled={busy !== null} onClick={() => void decide(run, true)}>
                    {busy === run.id ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Check aria-hidden="true" />} Approve
                  </Button>
                  <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void decide(run, false)}>
                    <X aria-hidden="true" /> Reject
                  </Button>
                </div>
              </Card>
            ))}
          </TabsContent>

          <TabsContent value="workflows" className="space-y-3 pt-4">
            <p className="text-sm text-muted-foreground">
              A workflow is an agent's daily routine: at its time ({workflows.timezone}) the agent does that job by itself with
              read-only access, and anything it wants to change waits in Approvals for a person.
              {!workflows.scheduler && " Workflows are not set up on this server (AGENTS_INTERNAL_TOKEN is empty)."}
            </p>
            <Card className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Workflow</TableHead>
                    <TableHead>Agent</TableHead>
                    <TableHead>On</TableHead>
                    <TableHead>Time</TableHead>
                    <TableHead>Last run</TableHead>
                    <TableHead />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {workflows.workflows.map((w) => (
                    <TableRow key={w.key}>
                      <TableCell className="max-w-md whitespace-normal">
                        <p className="font-medium">{w.name}</p>
                        <p className="text-xs text-muted-foreground">{w.description}</p>
                      </TableCell>
                      <TableCell>
                        <span className="flex items-center gap-2"><AgentAvatar agent={w.agent} size="sm" />{AGENT_NAMES[w.agent] ?? w.agent}</span>
                      </TableCell>
                      <TableCell>
                        <Checkbox aria-label={`${w.name} on`} checked={w.enabled} disabled={!w.can_change}
                                  onCheckedChange={(v) => void save(w.key, v === true, w.run_at)} />
                      </TableCell>
                      <TableCell>
                        <Input type="time" aria-label={`${w.name} time`} className="w-28" defaultValue={w.run_at}
                               disabled={!w.can_change}
                               onBlur={(e) => e.target.value && e.target.value !== w.run_at && void save(w.key, w.enabled, e.target.value)} />
                      </TableCell>
                      <TableCell>
                        {w.last_run ? (
                          <button type="button" className="text-left text-sm underline-offset-2 hover:underline"
                                  onClick={() => void show(w.last_run!.id)}>
                            <Badge variant={STATUS[w.last_run.status].variant}>{STATUS[w.last_run.status].label}</Badge>
                            <span className="block text-xs text-muted-foreground">{when(w.last_run.created_at)}</span>
                          </button>
                        ) : <span className="text-sm text-muted-foreground">Never</span>}
                      </TableCell>
                      <TableCell>
                        {w.can_change && (
                          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void runNow(w.key)}>
                            {busy === w.key ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Play aria-hidden="true" />} Run now
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Card>
          </TabsContent>

          <TabsContent value="history" className="pt-4">
            {runs.length === 0 ? <p className="text-muted-foreground">No runs yet.</p> : (
              <Card className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Run</TableHead>
                      <TableHead>Started by</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Last activity</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {runs.map((run) => (
                      <TableRow key={run.id} className="cursor-pointer" onClick={() => void show(run.id)}>
                        <TableCell className="max-w-md truncate font-medium">{run.title}</TableCell>
                        <TableCell>{run.kind === "workflow" ? "Workflow" : "You (chat)"}</TableCell>
                        <TableCell><Badge variant={STATUS[run.status].variant}>{STATUS[run.status].label}</Badge></TableCell>
                        <TableCell>{when(run.updated_at)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Card>
            )}
          </TabsContent>
        </Tabs>
      )}

      <Dialog open={openRun !== null} onOpenChange={(open) => !open && setOpenRun(null)}>
        <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
          {openRun && (
            <>
              <DialogHeader>
                <DialogTitle>{openRun.title}</DialogTitle>
                <DialogDescription>
                  {openRun.kind === "workflow" ? "Workflow run" : "Conversation"} · {STATUS[openRun.status].label} · {when(openRun.updated_at)}
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-3 text-sm">
                {openRun.conversation.map((turn, i) => (
                  <div key={i} className="space-y-1">
                    {openRun.kind === "chat" && <p className="font-medium">{turn.question}</p>}
                    {turn.answer && <p className="whitespace-pre-wrap rounded-lg border px-3 py-2">{turn.answer}</p>}
                  </div>
                ))}
                {openRun.approval && (
                  <p className="rounded-lg border border-primary/40 bg-primary/5 p-3">
                    Waiting: <span className="font-medium">{openRun.approval.title}</span>. {openRun.approval.summary}
                  </p>
                )}
                {openRun.steps.length > 0 && <StepsTrace steps={openRun.steps} />}
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
