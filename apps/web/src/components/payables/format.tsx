import { AlertTriangle, Ban, Banknote, CheckCircle2, CircleDashed, Inbox, PackageX, ShieldCheck, Tag, XCircle } from "lucide-react";

import type { MatchStatus, SIStatus } from "@/api";
import { Badge } from "@/components/ui/badge";

type Look = { label: string; icon: typeof CircleDashed; className: string };

const MUTED = "text-muted-foreground";
const AMBER = "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400";
const SKY = "border-sky-600/30 bg-sky-500/10 text-sky-700 dark:text-sky-400";
const GREEN = "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400";
const RED = "border-red-600/30 bg-red-500/10 text-red-700 dark:text-red-400";

export const SI_STATUS = {
  received: { label: "Received", icon: Inbox, className: MUTED },
  matched: { label: "Matched", icon: CheckCircle2, className: SKY },
  exception: { label: "Exception", icon: AlertTriangle, className: AMBER },
  approved: { label: "Approved", icon: ShieldCheck, className: SKY },
  paid: { label: "Paid", icon: Banknote, className: GREEN },
  rejected: { label: "Rejected", icon: XCircle, className: RED },
  cancelled: { label: "Withdrawn", icon: Ban, className: `${MUTED} line-through` },
} satisfies Record<SIStatus, Look>;

export const MATCH_STATUS = {
  matched: { label: "Matched", icon: CheckCircle2, className: GREEN },
  not_received: { label: "Not received", icon: PackageX, className: AMBER },
  price_over: { label: "Price too high", icon: Tag, className: RED },
  not_on_po: { label: "Not on PO", icon: XCircle, className: RED },
} satisfies Record<MatchStatus, Look>;

function LookBadge({ look }: { look: Look }) {
  const { label, icon: Icon, className } = look;
  return (
    <Badge variant="outline" className={className}>
      <Icon aria-hidden="true" /> {label}
    </Badge>
  );
}

export const SIStatusBadge = ({ status }: { status: SIStatus }) => <LookBadge look={SI_STATUS[status]} />;
export const MatchBadge = ({ status }: { status: MatchStatus }) => <LookBadge look={MATCH_STATUS[status]} />;

export const AP_ROLES = ["ap", "owner", "admin"];
