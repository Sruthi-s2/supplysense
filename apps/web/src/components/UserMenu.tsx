import { ChevronsUpDown, LogOut, Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { useState } from "react";

import { initials, signOut, type Me } from "@/api";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem, useSidebar } from "@/components/ui/sidebar";
import { getTheme, setTheme, type Theme } from "@/lib/theme";

export function UserMenu({ me }: { me: Me }) {
  const { isMobile } = useSidebar();
  const [theme, setThemeState] = useState<Theme>(getTheme());
  const name = me.user.name ?? me.user.username;

  const chooseTheme = (value: string) => {
    setTheme(value as Theme);
    setThemeState(value as Theme);
  };

  return (
    <SidebarMenu>
      <SidebarMenuItem>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <SidebarMenuButton size="lg" className="data-[state=open]:bg-sidebar-accent" aria-label="Account">
              <Avatar className="size-8 rounded-lg">
                <AvatarFallback className="rounded-lg">{initials(name)}</AvatarFallback>
              </Avatar>
              <div className="grid flex-1 text-left text-sm leading-tight">
                <span className="truncate font-medium">{name}</span>
                <span className="truncate text-xs text-muted-foreground">{me.user.email}</span>
              </div>
              <ChevronsUpDown className="ml-auto" aria-hidden="true" />
            </SidebarMenuButton>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="min-w-56 rounded-lg" side={isMobile ? "bottom" : "right"} align="end" sideOffset={4}>
            <DropdownMenuLabel className="font-normal">
              <p className="font-medium">{name}</p>
              <p className="text-xs text-muted-foreground">{me.user.email}</p>
              {me.platform_admin && (
                <p className="mt-1 flex items-center gap-1 text-xs text-primary">
                  <ShieldCheck className="size-3.5" aria-hidden="true" /> Platform admin
                </p>
              )}
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuLabel className="text-xs text-muted-foreground">Appearance</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={theme} onValueChange={chooseTheme}>
              <DropdownMenuRadioItem value="light"><Sun aria-hidden="true" /> Light</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="dark"><Moon aria-hidden="true" /> Dark</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="system"><Monitor aria-hidden="true" /> System</DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => signOut()}>
              <LogOut aria-hidden="true" /> Sign out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarMenuItem>
    </SidebarMenu>
  );
}
