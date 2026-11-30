import { CheckCircle2, CircleDashed, Clock, FileEdit, PackageCheck, Send, Truck, XCircle } from "lucide-react";

import type { POStatus } from "@/api";
import { Badge } from "@/components/ui/badge";

export const STATUS = {
  draft: { label: "Draft", icon: FileEdit, className: "text-muted-foreground" },
  pending_approval: { label: "Waiting approval", icon: Clock, className: "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400" },
  approved: { label: "Approved", icon: CheckCircle2, className: "border-sky-600/30 bg-sky-500/10 text-sky-700 dark:text-sky-400" },
  sent: { label: "Sent", icon: Send, className: "border-indigo-600/30 bg-indigo-500/10 text-indigo-700 dark:text-indigo-400" },
  partially_received: { label: "Partly received", icon: Truck, className: "border-violet-600/30 bg-violet-500/10 text-violet-700 dark:text-violet-400" },
  received: { label: "Received", icon: PackageCheck, className: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" },
  cancelled: { label: "Cancelled", icon: XCircle, className: "text-muted-foreground line-through" },
} satisfies Record<POStatus, { label: string; icon: typeof CircleDashed; className: string }>;

export function StatusBadge({ status }: { status: POStatus }) {
  const { label, icon: Icon, className } = STATUS[status];
  return (
    <Badge variant="outline" className={className}>
      <Icon aria-hidden="true" /> {label}
    </Badge>
  );
}

export function formatMoney(amount: string | number, currency = "USD"): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(Number(amount));
}

// "100.000" -> "100", "2.500" -> "2.5"
export function formatQuantity(quantity: string | number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 }).format(Number(quantity));
}

export function formatDate(value: string | null): string {
  if (!value) return "—";
  // Plain dates ("2026-12-15") are calendar days, so read them without a time zone shift.
  const date = value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value);
  return date.toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" });
}
