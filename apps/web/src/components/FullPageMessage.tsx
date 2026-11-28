import { Loader2 } from "lucide-react";

import { LogoMark } from "@/components/Logo";

export function FullPageMessage({ loading, message }: { loading?: boolean; message?: string }) {
  return (
    <div className="flex min-h-svh flex-col items-center justify-center gap-4 text-muted-foreground">
      <LogoMark className="size-10" />
      {loading ? <Loader2 className="size-5 animate-spin" aria-label="Loading" /> : <p>{message}</p>}
    </div>
  );
}
