import { Archive, ArchiveRestore, Link2, MoreHorizontal, Pencil, Plug, Plus, Search, Users } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type ConnectionRequest, type Partner } from "@/api";
import { ApiAccessDialog } from "@/components/partners/ApiAccessDialog";
import { ConnectDialog } from "@/components/partners/ConnectDialog";
import { ConnectionRequests } from "@/components/partners/ConnectionRequests";
import { ConnectionBadge, RoleBadges } from "@/components/partners/badges";
import { PartnerDialog } from "@/components/partners/PartnerDialog";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

type Kind = "all" | "customers" | "suppliers";

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export function PartnersPage() {
  const { alias = "" } = useParams();
  const company = useCompany(alias);
  const [partners, setPartners] = useState<Partner[] | null>(null);
  const [requests, setRequests] = useState<ConnectionRequest[]>([]);
  const [kind, setKind] = useState<Kind>("all");
  const [search, setSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [editing, setEditing] = useState<Partner | null>(null);
  const [partnerDialog, setPartnerDialog] = useState(false);
  const [connectDialog, setConnectDialog] = useState(false);
  const [apiAccess, setApiAccess] = useState<Partner | null>(null);

  const load = useCallback(async () => {
    try {
      const [list, connections] = await Promise.all([api.partners(alias, showArchived), api.connections(alias)]);
      setPartners(list);
      setRequests(connections);
    } catch (failure) {
      setPartners([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load partners.");
    }
  }, [alias, showArchived]);

  useEffect(() => {
    if (company.kind === "ready") load();
  }, [company.kind, load]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (partners ?? []).filter((p) =>
      (kind === "all" || (kind === "customers" ? p.is_customer : p.is_supplier)) &&
      (!term || p.name.toLowerCase().includes(term) || (p.contact_email ?? "").toLowerCase().includes(term)),
    );
  }, [partners, kind, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;

  const canManage = company.canManage("owner", "admin");
  const counts = {
    all: partners?.length ?? 0,
    customers: partners?.filter((p) => p.is_customer).length ?? 0,
    suppliers: partners?.filter((p) => p.is_supplier).length ?? 0,
  };

  async function setArchived(partner: Partner, archived: boolean) {
    try {
      await api.updatePartner(alias, partner.id, { status: archived ? "archived" : "active" });
      toast.success(archived ? `${partner.name} archived` : `${partner.name} restored`);
      load();
    } catch (failure) {
      toast.error(failure instanceof ApiError ? failure.message : "Could not change it. Try again.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Partners</h1>
          <p className="text-muted-foreground">The customers and suppliers {company.company.name} works with.</p>
        </div>
        {canManage && (
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setConnectDialog(true)}><Link2 aria-hidden="true" /> Connect company</Button>
            <Button onClick={() => { setEditing(null); setPartnerDialog(true); }}><Plus aria-hidden="true" /> Add partner</Button>
          </div>
        )}
      </div>

      <ConnectionRequests alias={alias} requests={requests} canManage={canManage} onChanged={load} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={kind} onValueChange={(value) => setKind(value as Kind)}>
          <TabsList>
            <TabsTrigger value="all">All ({counts.all})</TabsTrigger>
            <TabsTrigger value="customers">Customers ({counts.customers})</TabsTrigger>
            <TabsTrigger value="suppliers">Suppliers ({counts.suppliers})</TabsTrigger>
          </TabsList>
        </Tabs>
        <div className="flex items-center gap-4">
          <Label className="text-sm font-normal text-muted-foreground">
            <Checkbox checked={showArchived} onCheckedChange={(v) => setShowArchived(v === true)} /> Show archived
          </Label>
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or email"
                   className="w-64 pl-8" aria-label="Search partners" />
          </div>
        </div>
      </div>

      <Card className="py-0">
        {partners === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <Users className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{partners.length === 0 ? "Add your first partner" : "No partners match"}</p>
            <p className="text-sm">
              {partners.length === 0 ? "Add a business you buy from or sell to, or connect a company on SupplySense." : "Try another search or tab."}
            </p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Name</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>SupplySense</TableHead>
                <TableHead className="text-right">Payment terms</TableHead>
                <TableHead className="text-right">Credit limit</TableHead>
                {canManage && <TableHead className="w-12"><span className="sr-only">Actions</span></TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((partner) => (
                <TableRow key={partner.id} className={partner.status === "archived" ? "opacity-60" : undefined}>
                  <TableCell className="pl-4">
                    <p className="font-medium">{partner.name}</p>
                    {partner.contact_email && <p className="text-xs text-muted-foreground">{partner.contact_email}</p>}
                  </TableCell>
                  <TableCell><RoleBadges customer={partner.is_customer} supplier={partner.is_supplier} /></TableCell>
                  <TableCell><ConnectionBadge status={partner.connection_status} /></TableCell>
                  <TableCell className="text-right tabular-nums">Net {partner.payment_terms_days}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {partner.credit_limit ? money.format(Number(partner.credit_limit)) : <span className="text-muted-foreground">—</span>}
                  </TableCell>
                  {canManage && (
                    <TableCell>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button variant="ghost" size="icon" aria-label={`Actions for ${partner.name}`}><MoreHorizontal /></Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem onSelect={() => { setEditing(partner); setPartnerDialog(true); }}>
                            <Pencil aria-hidden="true" /> Edit
                          </DropdownMenuItem>
                          {partner.connection_status === "offline" && partner.status === "active" && (
                            <DropdownMenuItem onSelect={() => setApiAccess(partner)}><Plug aria-hidden="true" /> API access</DropdownMenuItem>
                          )}
                          {partner.status === "active" ? (
                            <DropdownMenuItem onSelect={() => setArchived(partner, true)}><Archive aria-hidden="true" /> Archive</DropdownMenuItem>
                          ) : (
                            <DropdownMenuItem onSelect={() => setArchived(partner, false)}><ArchiveRestore aria-hidden="true" /> Restore</DropdownMenuItem>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <PartnerDialog alias={alias} partner={editing} open={partnerDialog} onOpenChange={setPartnerDialog} onSaved={load} />
      <ApiAccessDialog alias={alias} partner={apiAccess} onOpenChange={(open) => !open && setApiAccess(null)} />
      <ConnectDialog alias={alias} open={connectDialog} onOpenChange={setConnectDialog} onSent={load} />
    </div>
  );
}
