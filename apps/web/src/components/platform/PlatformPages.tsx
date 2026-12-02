import { Building2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ApiError, type PlatformCompany, teamApi } from "@/api";
import { CloudAiCard } from "@/components/NoCompany";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

// Platform admin: every company with its status and size (never its business data); suspend or reactivate one.
export function CompaniesPage() {
  const [companies, setCompanies] = useState<PlatformCompany[] | null>(null);
  const [error, setError] = useState<string | null>(null);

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
      <div className="space-y-1">
        <h1 className="flex items-center gap-2 text-3xl font-semibold tracking-tight">
          <Building2 className="size-7" aria-hidden="true" /> Companies
        </h1>
        <p className="max-w-3xl text-muted-foreground">
          Every company on SupplySense. Suspending one stops everyone from opening it and hides it from other companies;
          its data is kept. You never see a company's business data here.
        </p>
      </div>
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
