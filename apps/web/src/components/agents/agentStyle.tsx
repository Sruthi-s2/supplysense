import { Bot, HandCoins, type LucideIcon, Package, ReceiptText, ShoppingCart } from "lucide-react";

// One look per agent, used everywhere an agent appears (home, Agent Studio, traces).
export interface AgentStyle {
  name: string;
  role: string;
  icon: LucideIcon;
  chip: string;  // icon background and colour
  dot: string;   // timeline dot
}

export const AGENT_STYLES: Record<string, AgentStyle> = {
  supervisor: { name: "Supervisor", role: "Reads your question and hands it to the right specialist", icon: Bot,
                chip: "bg-primary/10 text-primary", dot: "bg-primary" },
  collections: { name: "Collections agent", role: "Chases overdue customers, ranks late-payment risk, sends reminders",
                 icon: HandCoins, chip: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400", dot: "bg-emerald-500" },
  payables: { name: "Payables agent", role: "Explains matching exceptions, approves bills, raises disputes",
              icon: ReceiptText, chip: "bg-violet-500/10 text-violet-600 dark:text-violet-400", dot: "bg-violet-500" },
  procurement: { name: "Procurement agent", role: "Watches stock and drafts purchase orders to restock",
                 icon: ShoppingCart, chip: "bg-amber-500/10 text-amber-600 dark:text-amber-400", dot: "bg-amber-500" },
  sales: { name: "Sales agent", role: "Checks new customer orders against stock",
           icon: Package, chip: "bg-sky-500/10 text-sky-600 dark:text-sky-400", dot: "bg-sky-500" },
};

export const SPECIALISTS = ["collections", "payables", "procurement", "sales"];

export function agentStyle(agent: string): AgentStyle {
  return AGENT_STYLES[agent] ?? AGENT_STYLES.supervisor!;
}

export function AgentAvatar({ agent, size = "md" }: { agent: string; size?: "sm" | "md" }) {
  const style = agentStyle(agent);
  const Icon = style.icon;
  return (
    <span className={`inline-flex shrink-0 items-center justify-center rounded-xl ${style.chip} ${size === "sm" ? "size-7" : "size-10"}`}>
      <Icon className={size === "sm" ? "size-3.5" : "size-5"} aria-hidden="true" />
    </span>
  );
}

// The four specialists as a row of cards, for the home page and Agent Studio.
export function AgentTeam({ counts }: { counts?: Record<string, string | undefined> }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {SPECIALISTS.map((agent) => {
        const style = agentStyle(agent);
        return (
          <div key={agent} className="flex gap-3 rounded-xl border bg-card/80 p-3 shadow-xs backdrop-blur transition hover:-translate-y-0.5 hover:shadow-md">
            <AgentAvatar agent={agent} />
            <div className="min-w-0 space-y-0.5">
              <p className="text-sm font-semibold">{style.name}</p>
              <p className="text-xs leading-snug text-muted-foreground">{style.role}</p>
              {counts?.[agent] && <p className="pt-1 text-xs font-medium">{counts[agent]}</p>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
