import { MessageSquareWarning, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { toast } from "sonner";

import { ApiError, api, type DisputeSummary } from "@/api";
import { DisputeStatusBadge, REASONS } from "@/components/disputes/format";
import { formatDate, formatMoney } from "@/components/purchasing/format";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCompany } from "@/hooks/use-company";

// Whose move it is: the seller answers an open dispute, the buyer decides on a proposal.
const ourTurn = (d: DisputeSummary) => (d.status === "open" && d.side === "seller") || (d.status === "proposed" && d.side === "buyer");

const VIEWS: Record<string, { label: string; keep: (d: DisputeSummary) => boolean }> = {
  waiting: { label: "Waiting for us", keep: ourTurn },
  progress: { label: "In progress", keep: (d) => d.status === "open" || d.status === "proposed" },
  raised: { label: "Raised by us", keep: (d) => d.side === "buyer" },
  against: { label: "Raised against us", keep: (d) => d.side === "seller" },
  all: { label: "All", keep: () => true },
};

export function DisputesPage() {
  const { alias = "" } = useParams();
  const navigate = useNavigate();
  const company = useCompany(alias);
  const [disputes, setDisputes] = useState<DisputeSummary[] | null>(null);
  const [view, setView] = useState("progress");
  const [search, setSearch] = useState("");

  useEffect(() => {
    if (company.kind !== "ready") return;
    api.disputes(alias).then(setDisputes).catch((failure) => {
      setDisputes([]);
      toast.error(failure instanceof ApiError ? failure.message : "Could not load disputes.");
    });
  }, [alias, company.kind]);

  const counts = useMemo(() => Object.fromEntries(Object.entries(VIEWS).map(([key, { keep }]) =>
    [key, (disputes ?? []).filter(keep).length])), [disputes]);

  const visible = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (disputes ?? []).filter((d) => VIEWS[view]!.keep(d) && (!term ||
      [d.number, d.other_company, d.invoice_number, d.purchase_order_number].some((v) => v.toLowerCase().includes(term))));
  }, [disputes, view, search]);

  if (company.kind === "loading") return <Skeleton className="h-96" />;
  if (company.kind === "denied") return <p className="text-muted-foreground">{company.message}</p>;
  const open = (id: string) => navigate(`/c/${alias}/disputes/${id}`);

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-3xl font-semibold tracking-tight">Disputes</h1>
        <p className="max-w-3xl text-muted-foreground">
          Problems with an invoice between {company.company.name} and a connected partner. The seller proposes a credit and the
          buyer decides, so both sides agree. Raise one from a supplier invoice.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Tabs value={view} onValueChange={setView}>
          <TabsList>
            {Object.entries(VIEWS).map(([key, { label }]) => (
              <TabsTrigger key={key} value={key}>{label} ({counts[key] ?? 0})</TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search number, company or invoice"
                 className="w-72 pl-8" aria-label="Search disputes" />
        </div>
      </div>

      <Card className="py-0">
        {disputes === null ? (
          <div className="space-y-2 p-4">{[1, 2, 3].map((n) => <Skeleton key={n} className="h-10" />)}</div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center gap-2 py-14 text-center text-muted-foreground">
            <MessageSquareWarning className="size-10 opacity-60" aria-hidden="true" />
            <p className="font-medium text-foreground">{disputes.length === 0 ? "No disputes" : "Nothing here"}</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="pl-4">Number</TableHead>
                <TableHead>With</TableHead>
                <TableHead>We are</TableHead>
                <TableHead>Our invoice</TableHead>
                <TableHead>Reason</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Raised</TableHead>
                <TableHead className="text-right">Claimed</TableHead>
                <TableHead className="pr-4 text-right">Credit</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((d) => (
                <TableRow key={d.id} className="cursor-pointer" onClick={() => open(d.id)}>
                  <TableCell className="pl-4 font-medium">
                    <a href={`/c/${alias}/disputes/${d.id}`} className="hover:underline"
                       onClick={(e) => { e.preventDefault(); open(d.id); }}>{d.number}</a>
                  </TableCell>
                  <TableCell>{d.other_company}</TableCell>
                  <TableCell className="text-muted-foreground">{d.side === "buyer" ? "Buyer" : "Seller"}</TableCell>
                  <TableCell className="text-muted-foreground">{d.invoice_number}</TableCell>
                  <TableCell>{REASONS[d.reason]}</TableCell>
                  <TableCell><DisputeStatusBadge status={d.status} escalated={d.escalated} /></TableCell>
                  <TableCell className="tabular-nums">{formatDate(d.raised_at)}</TableCell>
                  <TableCell className="text-right tabular-nums">{formatMoney(d.claimed_amount, d.currency)}</TableCell>
                  <TableCell className="pr-4 text-right tabular-nums">
                    {d.agreed_credit ? formatMoney(d.agreed_credit, d.currency)
                      : d.proposed_credit ? `${formatMoney(d.proposed_credit, d.currency)} offered` : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </div>
  );
}
