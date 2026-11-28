import { Building2, ShieldCheck, UserX } from "lucide-react";

import type { Me } from "@/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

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
            Company onboarding and the cloud AI switch arrive in later steps.
          </CardContent>
        </Card>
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
