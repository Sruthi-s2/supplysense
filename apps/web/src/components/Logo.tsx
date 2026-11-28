import { cn } from "@/lib/utils";

// SupplySense mark: two arrows meeting, one deal seen from both sides (buyer and seller).
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={cn("size-8", className)}>
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path d="M8 12h12l-3.5-3.5M24 20H12l3.5 3.5" fill="none" strokeWidth="2.4" strokeLinecap="round"
            strokeLinejoin="round" className="stroke-primary-foreground" />
    </svg>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center gap-2 font-semibold tracking-tight", className)}>
      <LogoMark />
      SupplySense
    </span>
  );
}
