import { useEffect, useState } from "react";
import { useLocation } from "react-router";

import { api } from "@/api";
import { CONNECTIONS_CHANGED } from "@/components/partners/ConnectionRequests";
import { SidebarMenuBadge } from "@/components/ui/sidebar";

// The number of connection requests waiting for this company, shown on the Partners menu item.
// Rechecked when the page changes and right after a request is answered.
export function PendingRequestsBadge({ alias }: { alias: string }) {
  const { pathname } = useLocation();
  const [count, setCount] = useState(0);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const refresh = () => setTick((t) => t + 1);
    window.addEventListener(CONNECTIONS_CHANGED, refresh);
    return () => window.removeEventListener(CONNECTIONS_CHANGED, refresh);
  }, []);

  useEffect(() => {
    let active = true;
    api.connections(alias)
      .then((requests) => {
        if (active) setCount(requests.filter((r) => r.status === "pending" && r.direction === "incoming").length);
      })
      .catch(() => active && setCount(0)); // the badge is a hint; never an error on screen
    return () => { active = false; };
  }, [alias, pathname, tick]);

  if (count === 0) return null;
  return (
    <SidebarMenuBadge className="bg-primary text-primary-foreground" aria-label={`${count} connection ${count === 1 ? "request" : "requests"} waiting`}>
      {count}
    </SidebarMenuBadge>
  );
}
