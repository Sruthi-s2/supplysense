import { ArrowRight, Building2, Cloud, Inbox, type LucideIcon, ShieldCheck, Sparkles, UserX } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { ApiError, agentsApi, type Me, type ModelInfo, teamApi } from "@/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";

export function NoCompany({ me }: { me: Me }) {
  if (me.platform_admin) {
    return (
      <div className="space-y-8">
        <div className="space-y-1">
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
            <ShieldCheck className="size-4" aria-hidden="true" /> Platform admin
          </p>
          <h1 className="text-3xl font-semibold tracking-tight">Platform administration</h1>
        </div>
        <p className="max-w-3xl text-muted-foreground">
          You run onboarding and the platform. You never see a company's orders, invoices or payments.
        </p>
        <PlatformTiles />
        <CloudAiCard />
      </div>
    );
  }
  return (
    <Card className="mx-auto max-w-md">
      <CardHeader className="items-center text-center">
        <UserX className="size-8 text-muted-foreground" aria-hidden="true" />
        <CardTitle>No company yet</CardTitle>
        <CardDescription>
          You are signed in, but no company has given you a role yet. Ask your company's admin to add you.
        </CardDescription>
      </CardHeader>
    </Card>
  );
}

function PlatformTiles() {
  const [counts, setCounts] = useState<{ newRequests?: number; companies?: number; suspended?: number }>({});
  const [cloud, setCloud] = useState<boolean | null>(null);

  useEffect(() => {
    teamApi.demoRequests().then((r) => setCounts((c) => ({ ...c, newRequests: r.filter((x) => x.status === "new").length })))
      .catch(() => undefined);
    teamApi.companies().then((list) => setCounts((c) => ({
      ...c, companies: list.length, suspended: list.filter((x) => x.status === "suspended").length,
    }))).catch(() => undefined);
    agentsApi.platformSettings().then((s) => setCloud(s.cloud_enabled)).catch(() => undefined);
  }, []);

  const tiles: { to: string; icon: LucideIcon; title: string; value: string; text: string }[] = [
    { to: "/demo-requests", icon: Inbox, title: "Demo requests",
      value: counts.newRequests === undefined ? "—" : `${counts.newRequests} new`,
      text: "Businesses that asked for a demo. After the call, onboard them from here." },
    { to: "/companies", icon: Building2, title: "Companies",
      value: counts.companies === undefined ? "—" : `${counts.companies} on SupplySense`,
      text: counts.suspended ? `${counts.suspended} suspended. Onboard, suspend or reactivate.` : "Onboard, suspend or reactivate companies." },
    { to: "/ai-settings", icon: Sparkles, title: "AI settings",
      value: cloud === null ? "—" : cloud ? "Cloud model offered" : "Local model only",
      text: "Which AI model the agents may use." },
  ];
  return (
    <div className="grid gap-4 md:grid-cols-3">
      {tiles.map(({ to, icon: Icon, title, value, text }) => (
        <Link key={to} to={to} className="group rounded-xl focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <Card className="h-full transition group-hover:-translate-y-0.5 group-hover:shadow-md">
            <CardHeader>
              <CardDescription className="flex items-center gap-2"><Icon className="size-4" aria-hidden="true" /> {title}</CardDescription>
              <CardTitle className="text-2xl">{value}</CardTitle>
            </CardHeader>
            <CardContent className="flex items-end justify-between gap-2 text-sm text-muted-foreground">
              <span>{text}</span>
              <ArrowRight className="size-4 shrink-0 transition group-hover:translate-x-0.5" aria-hidden="true" />
            </CardContent>
          </Card>
        </Link>
      ))}
    </div>
  );
}

// Level 1 of the cloud AI switch: the platform offers the cloud model (Anthropic, OpenAI or Bedrock, set in the agents service's settings). Level 2: each company's owner opts in.
// Until both are on, every company's agents use the local model.
export function CloudAiCard() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [models, setModels] = useState<ModelInfo | null>(null);

  useEffect(() => {
    agentsApi.platformSettings().then((s) => setEnabled(s.cloud_enabled)).catch(() => setEnabled(false));
    agentsApi.modelInfo().then(setModels).catch(() => setModels(null));
  }, []);

  async function change(on: boolean) {
    try {
      setEnabled((await agentsApi.setPlatformCloud(on)).cloud_enabled);
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not change the setting.");
    }
  }

  return (
    <Card className="max-w-2xl">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Cloud className="size-5" aria-hidden="true" /> Cloud AI
        </CardTitle>
        <CardDescription>
          The AI agents run on a local model (Qwen) by default. Offering the cloud model lets each company's owner
          choose it; a company's data goes to the cloud model only after its owner opts in.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {models && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-lg border bg-muted/40 p-3 text-sm">
            <dt className="text-muted-foreground">Local</dt>
            <dd>{models.local.name} · <span className="font-mono text-xs">{models.local.model}</span></dd>
            <dt className="text-muted-foreground">Cloud</dt>
            <dd>
              {models.cloud.name} · <span className="font-mono text-xs">{models.cloud.model}</span>{" "}
              <span className={models.cloud.key_set ? "text-emerald-600" : "text-amber-600"}>
                ({models.cloud.key_set ? "key set" : "no key set"})
              </span>
            </dd>
            <dd className="col-span-2 pt-1 text-xs text-muted-foreground">
              The provider and its key are set by the operator in the server's .env file (AGENTS_CLOUD_PROVIDER),
              never in the app, so keys are never stored in the database or shown in a browser.
            </dd>
          </dl>
        )}
        {enabled !== null && (
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={enabled} onCheckedChange={(v) => void change(v === true)} />
            Offer the cloud model to companies
          </label>
        )}
      </CardContent>
    </Card>
  );
}
