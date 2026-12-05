import { ShieldCheck } from "lucide-react";
import type { CSSProperties } from "react";
import { Outlet, useLocation, useNavigate, useParams } from "react-router";

import type { Me } from "@/api";
import { AgentsPanel } from "@/components/agents/AgentsPanel";
import { CompanySwitcher } from "@/components/CompanySwitcher";
import { Logo } from "@/components/Logo";
import { navigationFor, PLATFORM_NAVIGATION } from "@/components/navigation";
import { PendingRequestsBadge } from "@/components/partners/PendingRequestsBadge";
import { UserMenu } from "@/components/UserMenu";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarRail,
  SidebarTrigger,
} from "@/components/ui/sidebar";

export function AppShell({ me }: { me: Me }) {
  const { alias } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const company = me.companies.find((c) => c.alias === alias);
  // The platform team's area is styled as a separate "Admin console" (a dark frame and its own label), so it is
  // never confused with a company workspace.
  const isConsole = me.companies.length === 0 && me.platform_admin;
  const groups = me.companies.length > 0 ? navigationFor(company?.roles ?? []) : PLATFORM_NAVIGATION;
  const base = alias ? `/c/${alias}` : "";
  // A page belongs to a sidebar item if it is that item's address or below it (a PO's page is under "Purchase orders").
  const isUnder = (path: string) => {
    const target = `${base}${path && `/${path}`}` || "/";
    return location.pathname === target || (path !== "" && location.pathname.startsWith(`${target}/`));
  };
  const pageTitle = groups.flatMap((g) => g.items).find((item) => item.path !== undefined && isUnder(item.path))?.title ?? "Home";

  return (
    <SidebarProvider style={isConsole ? CONSOLE_THEME : undefined}>
      <Sidebar collapsible="icon" variant="inset">
        <SidebarHeader>
          {me.companies.length > 0 ? (
            <CompanySwitcher companies={me.companies} current={alias} />
          ) : (
            <div className="space-y-1 px-2 py-1.5">
              <Logo />
              {isConsole && (
                <p className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-0.5 text-xs font-medium tracking-wide text-sidebar-foreground">
                  <ShieldCheck className="size-3.5" aria-hidden="true" /> Admin console
                </p>
              )}
            </div>
          )}
        </SidebarHeader>

        <SidebarContent>
          {groups.map((group) => (
            <SidebarGroup key={group.label}>
              <SidebarGroupLabel>{group.label}</SidebarGroupLabel>
              <SidebarMenu>
                {group.items.map((item) => {
                  const target = item.path !== undefined ? `${base}${item.path && `/${item.path}`}` || "/" : null;
                  return (
                    <SidebarMenuItem key={item.title}>
                      <SidebarMenuButton
                        tooltip={item.title}
                        disabled={!target}
                        isActive={item.path !== undefined && isUnder(item.path)}
                        onClick={() => target && navigate(target)}
                      >
                        <item.icon aria-hidden="true" />
                        <span>{item.title}</span>
                      </SidebarMenuButton>
                      {company && item.path === "partners" && <PendingRequestsBadge alias={company.alias} />}
                      {!target && item.path === undefined && <SidebarMenuBadge className="text-[10px] text-muted-foreground">Soon</SidebarMenuBadge>}
                    </SidebarMenuItem>
                  );
                })}
              </SidebarMenu>
            </SidebarGroup>
          ))}
        </SidebarContent>

        <SidebarFooter>
          <UserMenu me={me} />
        </SidebarFooter>
        <SidebarRail />
      </Sidebar>

      <SidebarInset>
        <header className="flex h-14 shrink-0 items-center gap-2 border-b px-4">
          <SidebarTrigger className="-ml-1" />
          <Separator orientation="vertical" className="mr-2 data-[orientation=vertical]:h-4" />
          <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-sm">
            <span className="text-muted-foreground">{company?.name ?? (isConsole ? "Admin console" : "SupplySense")}</span>
            <span className="text-muted-foreground/50">/</span>
            <span className="font-medium">{pageTitle}</span>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {me.platform_admin && !isConsole && <Badge variant="secondary">Platform admin</Badge>}
            {company && <AgentsPanel company={company} />}
          </div>
        </header>
        <div className="flex-1 p-4 md:p-8">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  );
}

// The admin console's colours: a deep indigo frame instead of the light company workspace.
const CONSOLE_THEME = {
  "--sidebar": "oklch(0.24 0.05 275)",
  "--sidebar-foreground": "oklch(0.95 0.01 270)",
  "--sidebar-accent": "oklch(0.33 0.07 275)",
  "--sidebar-accent-foreground": "oklch(0.99 0 0)",
  "--sidebar-border": "oklch(1 0 0 / 12%)",
  "--sidebar-ring": "oklch(0.7 0.12 275)",
} as CSSProperties;
