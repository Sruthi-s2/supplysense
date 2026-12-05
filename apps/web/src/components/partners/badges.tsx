import { CircleDashed, Link2, Unplug } from "lucide-react";

import type { ConnectionStatus } from "@/api";
import { Badge } from "@/components/ui/badge";

export function RoleBadges({ customer, supplier }: { customer: boolean; supplier: boolean }) {
  return (
    <div className="flex flex-wrap gap-1">
      {customer && <Badge variant="secondary">Customer</Badge>}
      {supplier && <Badge variant="outline">Supplier</Badge>}
    </div>
  );
}

const CONNECTION = {
  connected: { label: "Connected", icon: Link2, className: "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" },
  invited: { label: "Invited", icon: CircleDashed, className: "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400" },
  offline: { label: "Not on SupplySense", icon: Unplug, className: "text-muted-foreground" },
} as const;

export function ConnectionBadge({ status }: { status: ConnectionStatus }) {
  const { label, icon: Icon, className } = CONNECTION[status];
  return (
    <Badge variant="outline" className={className}>
      <Icon aria-hidden="true" /> {label}
    </Badge>
  );
}
