import type { AgingBucket, ReminderStage } from "@/api";

export const AR_ROLES = ["ar", "owner", "admin"];

export const STAGES: Record<ReminderStage, string> = {
  before_due: "3 days before due",
  due: "On the due date",
  overdue_7: "7 days overdue",
  overdue_14: "14 days overdue",
  overdue_30: "30 days overdue",
};

export const BUCKETS: { key: AgingBucket; label: string; className: string }[] = [
  { key: "not_due", label: "Not due yet", className: "bg-emerald-500" },
  { key: "days_1_7", label: "1–7 days late", className: "bg-amber-400" },
  { key: "days_8_14", label: "8–14 days", className: "bg-amber-500" },
  { key: "days_15_30", label: "15–30 days", className: "bg-orange-600" },
  { key: "days_over_30", label: "Over 30 days", className: "bg-red-600" },
];
