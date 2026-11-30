import { Outlet, useLocation, useNavigate, useParams } from "react-router";

import type { Me } from "@/api";
import { AssistantPanel } from "@/components/AssistantPanel";
import { CompanySwitcher } from "@/components/CompanySwitcher";
import { Logo } from "@/components/Logo";
import { NAVIGATION, PLATFORM_NAVIGATION } from "@/components/navigation";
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
  const groups = me.companies.length > 0 ? NAVIGATION : PLATFORM_NAVIGATION;
  const base = alias ? `/c/${alias}` : "";
  // A page belongs to a sidebar item if it is that item's address or below it (a PO's page is under "Purchase orders").
  const isUnder = (path: string) => {
    const target = `${base}${path && `/${path}`}` || "/";
    return location.pathname === target || (path !== "" && location.pathname.startsWith(`${target}/`));
  };
  const pageTitle = groups.flatMap((g) => g.items).find((item) => item.path !== undefined && isUnder(item.path))?.title ?? "Home";

  return (
    <SidebarProvider>
      <Sidebar collapsible="icon" variant="inset">
        <SidebarHeader>
          {me.companies.length > 0 ? (
            <CompanySwitcher companies={me.companies} current={alias} />
          ) : (
            <Logo className="px-2 py-1.5" />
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
            <span className="text-muted-foreground">{company?.name ?? (me.platform_admin ? "Platform" : "SupplySense")}</span>
            <span className="text-muted-foreground/50">/</span>
            <span className="font-medium">{pageTitle}</span>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {me.platform_admin && <Badge variant="secondary">Platform admin</Badge>}
            {company && <AssistantPanel companyName={company.name} />}
          </div>
        </header>
        <div className="flex-1 p-4 md:p-8">
          <Outlet />
        </div>
      </SidebarInset>
    </SidebarProvider>
  );
}
