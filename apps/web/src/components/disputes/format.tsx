import { Ban, CheckCircle2, CircleDashed, Hourglass, MessageSquareWarning } from "lucide-react";

import type { DisputeReason, DisputeStatus } from "@/api";
import { Badge } from "@/components/ui/badge";

type Look = { label: string; icon: typeof CircleDashed; className: string };

export const DISPUTE_STATUS = {
  open: { label: "Open", icon: MessageSquareWarning, className: "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400" },
  proposed: { label: "Credit proposed", icon: Hourglass, className: "border-sky-600/30 bg-sky-500/10 text-sky-700 dark:text-sky-400" },
  resolved: { label: "Resolved", icon: CheckCircle2, className: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" },
  withdrawn: { label: "Withdrawn", icon: Ban, className: "text-muted-foreground line-through" },
} satisfies Record<DisputeStatus, Look>;

export const REASONS: Record<DisputeReason, string> = {
  short_delivery: "Short delivery",
  price: "Price",
  quality: "Quality",
  wrong_item: "Wrong item",
  other: "Other",
};

export function DisputeStatusBadge({ status, escalated = false }: { status: DisputeStatus; escalated?: boolean }) {
  const { label, icon: Icon, className } = DISPUTE_STATUS[status];
  return (
    <span className="inline-flex flex-wrap gap-1">
      <Badge variant="outline" className={className}><Icon aria-hidden="true" /> {label}</Badge>
      {escalated && ["open", "proposed"].includes(status) && (
        <Badge variant="outline" className="border-red-600/30 bg-red-500/10 text-red-700 dark:text-red-400">With owners</Badge>
      )}
    </span>
  );
}

export const BUYER_ROLES = ["ap", "owner", "admin"];
export const SELLER_ROLES = ["ar", "owner", "admin"];
