import { Inbox, Link2, PenLine, Plug } from "lucide-react";

import type { Channel } from "@/api";
import { Badge } from "@/components/ui/badge";

// Where an order or invoice came from, so one list can hold every source.
export const SOURCES: Record<Channel, { label: string; icon: typeof Link2 }> = {
  supplysense: { label: "SupplySense", icon: Link2 },
  api: { label: "Partner API", icon: Plug },
  email: { label: "Email", icon: Inbox },
  manual: { label: "Typed in", icon: PenLine },
};

export function SourceBadge({ channel }: { channel: Channel }) {
  const { label, icon: Icon } = SOURCES[channel] ?? SOURCES.manual;
  return (
    <Badge variant="outline" className="font-normal text-muted-foreground">
      <Icon aria-hidden="true" /> {label}
    </Badge>
  );
}
