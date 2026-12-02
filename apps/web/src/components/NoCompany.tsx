import { Building2, Cloud, ShieldCheck, UserX } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, agentsApi, type Me } from "@/api";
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
        <Card className="max-w-2xl">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Building2 className="size-5" aria-hidden="true" /> Companies
            </CardTitle>
            <CardDescription>
              Platform admins onboard and manage companies. They never see a company's orders, invoices or payments.
            </CardDescription>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            Businesses ask for a demo on the website; they appear under Demo requests. After the demo, onboard the
            company there (or under Companies): SupplySense creates it and emails its owner an invitation. Suspend or
            reactivate companies under Companies, and offer the cloud model under AI settings.
          </CardContent>
        </Card>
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

// Level 1 of the cloud AI switch: the platform offers the cloud model (Anthropic, OpenAI or Bedrock, set in the agents service's settings). Level 2: each company's owner opts in.
// Until both are on, every company's agents use the local model.
export function CloudAiCard() {
  const [enabled, setEnabled] = useState<boolean | null>(null);

  useEffect(() => {
    agentsApi.platformSettings().then((s) => setEnabled(s.cloud_enabled)).catch(() => setEnabled(false));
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
      <CardContent>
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
