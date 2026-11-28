import { Building2, Check, ChevronsUpDown } from "lucide-react";
import { useNavigate } from "react-router";

import { ROLE_LABELS, initials, type Company } from "@/api";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem, useSidebar } from "@/components/ui/sidebar";

export function CompanySwitcher({ companies, current }: { companies: Company[]; current?: string }) {
  const navigate = useNavigate();
  const { isMobile } = useSidebar();
  const active = companies.find((company) => company.alias === current);

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <SidebarMenuButton size="lg" className="data-[state=open]:bg-sidebar-accent" aria-label="Switch company">
              <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-sidebar-primary text-xs font-semibold text-sidebar-primary-foreground">
                {active ? initials(active.name) : <Building2 className="size-4" />}
              </div>
              <div className="grid flex-1 text-left text-sm leading-tight">
                <span className="truncate font-medium">{active?.name ?? "Choose a company"}</span>
                <span className="truncate text-xs text-muted-foreground">
                  {active ? active.roles.map((role) => ROLE_LABELS[role] ?? role).join(", ") : `${companies.length} companies`}
                </span>
              </div>
              <ChevronsUpDown className="ml-auto" aria-hidden="true" />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent
            className="w-(--radix-dropdown-menu-trigger-width) min-w-60 rounded-lg"
            side={isMobile ? "bottom" : "right"}
            align="start"
            sideOffset={4}
          >
            <DropdownMenuLabel className="text-xs text-muted-foreground">Your companies</DropdownMenuLabel>
            {companies.map((company) => (
              <DropdownMenuItem key={company.alias} onSelect={() => navigate(`/c/${company.alias}`)} className="gap-2 p-2">
                <div className="flex size-6 items-center justify-center rounded-md border text-[10px] font-semibold">
                  {initials(company.name)}
                </div>
                {company.name}
                {company.alias === current && <Check className="ml-auto" aria-label="current" />}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}
