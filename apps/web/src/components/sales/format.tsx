import { Banknote, CheckCircle2, CircleDashed, FileCheck2, FileEdit, Inbox, Truck, XCircle } from "lucide-react";

import type { InvoiceStatus, SOStatus } from "@/api";
import { Badge } from "@/components/ui/badge";

type Look = { label: string; icon: typeof CircleDashed; className: string };

const MUTED = "text-muted-foreground";
const AMBER = "border-amber-600/30 bg-amber-500/10 text-amber-700 dark:text-amber-400";
const SKY = "border-sky-600/30 bg-sky-500/10 text-sky-700 dark:text-sky-400";
const VIOLET = "border-violet-600/30 bg-violet-500/10 text-violet-700 dark:text-violet-400";
const GREEN = "border-emerald-600/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400";
const RED = "border-red-600/30 bg-red-500/10 text-red-700 dark:text-red-400";

export const ORDER_STATUS = {
  new: { label: "New", icon: Inbox, className: AMBER },
  accepted: { label: "Accepted", icon: CheckCircle2, className: SKY },
  rejected: { label: "Rejected", icon: XCircle, className: RED },
  shipped: { label: "Shipped", icon: Truck, className: VIOLET },
  invoiced: { label: "Invoiced", icon: FileCheck2, className: GREEN },
  cancelled: { label: "Cancelled", icon: XCircle, className: `${MUTED} line-through` },
} satisfies Record<SOStatus, Look>;

export const INVOICE_STATUS = {
  draft: { label: "Draft", icon: FileEdit, className: MUTED },
  issued: { label: "Issued", icon: FileCheck2, className: SKY },
  paid: { label: "Paid", icon: Banknote, className: GREEN },
  cancelled: { label: "Cancelled", icon: XCircle, className: `${MUTED} line-through` },
} satisfies Record<InvoiceStatus, Look>;

function LookBadge({ look, prefix }: { look: Look; prefix?: string }) {
  const { label, icon: Icon, className } = look;
  return (
    <Badge variant="outline" className={className}>
      <Icon aria-hidden="true" /> {prefix}{label}
    </Badge>
  );
}

export const OrderStatusBadge = ({ status }: { status: SOStatus }) => <LookBadge look={ORDER_STATUS[status]} />;
export const InvoiceStatusBadge = ({ status }: { status: InvoiceStatus }) => <LookBadge look={INVOICE_STATUS[status]} />;

// On the buyer's purchase order: what the connected supplier has done with it. Same colours as their sales order.
export const SupplierStatusBadge = ({ status }: { status: SOStatus }) => (
  <LookBadge look={ORDER_STATUS[status]} prefix="Supplier: " />
);

export const SALES_ROLES = ["sales", "owner", "admin"];
export const INVOICE_ROLES = ["ar", "owner", "admin"];

export function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium text-muted-foreground uppercase">{label}</p>
      <p className="whitespace-pre-line">{value}</p>
    </div>
  );
}
