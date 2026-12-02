import { Building2, Inbox, Plus } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, type DemoRequest, type DemoRequestStatus, type OnboardInput, type PlatformCompany, teamApi } from "@/api";
import { CloudAiCard } from "@/components/NoCompany";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

// Platform admin: every company with its status and size (never its business data); suspend or reactivate one.
export function CompaniesPage() {
  const [companies, setCompanies] = useState<PlatformCompany[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [onboarding, setOnboarding] = useState(false);

  useEffect(() => {
    teamApi.companies().then(setCompanies).catch((failure) =>
      setError(failure instanceof ApiError ? failure.message : "Could not load companies."));
  }, []);

  async function change(company: PlatformCompany) {
    const next = company.status === "active" ? "suspended" : "active";
    try {
      setCompanies(await teamApi.setCompanyStatus(company.alias, next));
      toast.success(`${company.name} is ${next}.`);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not change the company.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="flex items-center gap-2 text-3xl font-semibold tracking-tight">
            <Building2 className="size-7" aria-hidden="true" /> Companies
          </h1>
          <p className="max-w-3xl text-muted-foreground">
            Every company on SupplySense. Suspending one stops everyone from opening it and hides it from other
            companies; its data is kept. You never see a company's business data here.
          </p>
        </div>
        <Button onClick={() => setOnboarding(true)}>
          <Plus aria-hidden="true" /> Onboard a company
        </Button>
      </div>
      <OnboardDialog open={onboarding} onOpenChange={setOnboarding}
                     onDone={() => void teamApi.companies().then(setCompanies)} />
      {error && <p className="text-destructive">{error}</p>}
      {!companies && !error && <Skeleton className="h-64" />}
      {companies && (
        <Card className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Company</TableHead>
                <TableHead>Members</TableHead>
                <TableHead>Cloud AI</TableHead>
                <TableHead>Status</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {companies.map((company) => (
                <TableRow key={company.alias}>
                  <TableCell>
                    <p className="font-medium">{company.name}</p>
                    <p className="text-xs text-muted-foreground">{company.alias}</p>
                  </TableCell>
                  <TableCell>{company.members}</TableCell>
                  <TableCell>{company.cloud_ai_opt_in ? "Opted in" : "Local only"}</TableCell>
                  <TableCell>
                    <Badge variant={company.status === "active" ? "secondary" : "destructive"}>
                      {company.status === "active" ? "Active" : "Suspended"}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant="outline" onClick={() => void change(company)}>
                      {company.status === "active" ? "Suspend" : "Reactivate"}
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}
    </div>
  );
}

export function AiSettingsPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-semibold tracking-tight">AI settings</h1>
      <CloudAiCard />
    </div>
  );
}

// Platform admin: businesses that asked for a demo on the website. After the demo, "Onboard" creates the company.
const STATUS_LABELS: Record<DemoRequestStatus, string> = {
  new: "New", contacted: "Contacted", onboarded: "Onboarded", declined: "Declined",
};

export function DemoRequestsPage() {
  const [requests, setRequests] = useState<DemoRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [onboarding, setOnboarding] = useState<DemoRequest | null>(null);

  const load = () => teamApi.demoRequests().then(setRequests).catch((failure) =>
    setError(failure instanceof ApiError ? failure.message : "Could not load demo requests."));
  useEffect(() => {
    void load();
  }, []);

  async function mark(request: DemoRequest, status: Exclude<DemoRequestStatus, "onboarded">) {
    try {
      setRequests(await teamApi.setDemoRequestStatus(request.id, status));
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not update the request.");
    }
  }

  const open = requests?.filter((r) => r.status === "new").length ?? 0;
  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="flex items-center gap-2 text-3xl font-semibold tracking-tight">
          <Inbox className="size-7" aria-hidden="true" /> Demo requests
        </h1>
        <p className="max-w-3xl text-muted-foreground">
          Businesses that asked for a demo on the website. There is no self sign-up: after the demo, onboard the
          company here. SupplySense creates it and emails its owner an invitation; the owner then invites the team.
        </p>
      </div>
      {error && <p className="text-destructive">{error}</p>}
      {!requests && !error && <Skeleton className="h-64" />}
      {requests && requests.length === 0 && (
        <Card className="p-10 text-center text-muted-foreground">No demo requests yet.</Card>
      )}
      {requests && requests.length > 0 && (
        <>
          <p className="text-sm text-muted-foreground">{open} new · {requests.length} in total</p>
          <Card className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Business</TableHead>
                  <TableHead>Contact</TableHead>
                  <TableHead>Message</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {requests.map((request) => (
                  <TableRow key={request.id}>
                    <TableCell>
                      <p className="font-medium">{request.company_name}</p>
                      <p className="text-xs text-muted-foreground">
                        {request.team_size ? `${request.team_size} people · ` : ""}
                        {new Date(request.created_at).toLocaleDateString()}
                      </p>
                    </TableCell>
                    <TableCell>
                      <p>{request.name}{request.job_title ? `, ${request.job_title}` : ""}</p>
                      <a className="text-xs text-primary hover:underline" href={`mailto:${request.email}`}>{request.email}</a>
                    </TableCell>
                    <TableCell className="max-w-xs whitespace-normal text-sm text-muted-foreground">
                      {request.message ?? "—"}
                    </TableCell>
                    <TableCell>
                      <Badge variant={request.status === "onboarded" ? "secondary" : request.status === "declined"
                        ? "outline" : "default"}>
                        {STATUS_LABELS[request.status]}
                      </Badge>
                      {request.company_alias && <p className="mt-1 text-xs text-muted-foreground">{request.company_alias}</p>}
                    </TableCell>
                    <TableCell className="space-x-2 text-right whitespace-nowrap">
                      {request.status !== "onboarded" && (
                        <>
                          {request.status === "new" && (
                            <Button size="sm" variant="ghost" onClick={() => void mark(request, "contacted")}>
                              Mark contacted
                            </Button>
                          )}
                          {request.status !== "declined" ? (
                            <Button size="sm" variant="ghost" onClick={() => void mark(request, "declined")}>Decline</Button>
                          ) : (
                            <Button size="sm" variant="ghost" onClick={() => void mark(request, "new")}>Reopen</Button>
                          )}
                          <Button size="sm" onClick={() => setOnboarding(request)}>Onboard</Button>
                        </>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
        </>
      )}
      <OnboardDialog open={onboarding !== null} onOpenChange={(value) => !value && setOnboarding(null)}
                     request={onboarding} onDone={() => void load()} />
    </div>
  );
}

// "Ember Roasters Ltd." -> "ember-roasters-ltd": the company's SupplySense ID, used in addresses and by partners.
export function suggestAlias(name: string): string {
  return name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 63);
}

function OnboardDialog({ open, onOpenChange, request, onDone }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  request?: DemoRequest | null;
  onDone: () => void;
}) {
  const [form, setForm] = useState({ name: "", alias: "", owner_name: "", owner_email: "" });
  const [aliasTouched, setAliasTouched] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setForm({ name: request?.company_name ?? "", alias: suggestAlias(request?.company_name ?? ""),
              owner_name: request?.name ?? "", owner_email: request?.email ?? "" });
    setAliasTouched(false);
  }, [open, request]);

  function setName(name: string) {
    setForm((current) => ({ ...current, name, alias: aliasTouched ? current.alias : suggestAlias(name) }));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    const input: OnboardInput = { ...form, ...(request ? { demo_request_id: request.id } : {}) };
    try {
      const result = await teamApi.onboard(input);
      toast.success(result.email_sent
        ? `${result.company.name} is ready. ${form.owner_name} got an email to choose a password.`
        : `${result.company.name} is ready. ${form.owner_name} already has a sign-in and will see it next time.`);
      onOpenChange(false);
      onDone();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not onboard the company.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Onboard a company</DialogTitle>
          <DialogDescription>
            Creates the company and its sign-in organization in Keycloak, the login server, then emails the owner a
            link to choose a password. The owner invites the rest of the team.
          </DialogDescription>
        </DialogHeader>
        <form id="onboard-form" onSubmit={(event) => void submit(event)} className="grid gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="onboard-name">Company name</Label>
            <Input id="onboard-name" required minLength={2} maxLength={200} value={form.name}
                   onChange={(event) => setName(event.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="onboard-alias">SupplySense ID</Label>
            <Input id="onboard-alias" required minLength={3} maxLength={63} pattern="[a-z0-9]+(-[a-z0-9]+)*"
                   value={form.alias}
                   onChange={(event) => { setAliasTouched(true); setForm({ ...form, alias: event.target.value }); }} />
            <p className="text-xs text-muted-foreground">Lower-case letters, digits and dashes. Partners find the company by it.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="onboard-owner">Owner's name</Label>
              <Input id="onboard-owner" required maxLength={200} value={form.owner_name}
                     onChange={(event) => setForm({ ...form, owner_name: event.target.value })} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="onboard-email">Owner's email</Label>
              <Input id="onboard-email" required type="email" maxLength={320} value={form.owner_email}
                     onChange={(event) => setForm({ ...form, owner_email: event.target.value })} />
            </div>
          </div>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" form="onboard-form" disabled={saving}>
            {saving ? "Creating…" : "Create company and invite owner"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
