import {
  ArrowLeftRight,
  Bot,
  Boxes,
  FileText,
  HandCoins,
  Home,
  type LucideIcon,
  MessageSquareWarning,
  Package,
  Building2,
  Inbox,
  Sparkles,
  ShoppingCart,
  UserCog,
  Users,
} from "lucide-react";

export interface NavItem {
  title: string;
  icon: LucideIcon;
  path?: string; // relative to the company, e.g. "" for home; missing = not built yet
  roles?: string[]; // who needs this page; missing = everyone. Owners, admins and viewers see every page.
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

// The modules, grouped the way a business thinks about them. Items without a path are shown as "Soon".
export const NAVIGATION: NavGroup[] = [
  { label: "Overview", items: [{ title: "Home", icon: Home, path: "" }] },
  {
    label: "AI agents",
    items: [
      { title: "Agent Studio", icon: Bot, path: "agents" },
      { title: "Document inbox", icon: Inbox, path: "inbox", roles: ["sales", "buyer", "ap"] },
    ],
  },
  {
    label: "Buy",
    items: [
      { title: "Purchase orders", icon: ShoppingCart, path: "purchase-orders", roles: ["buyer", "ap"] },
      { title: "Supplier invoices", icon: FileText, path: "supplier-invoices", roles: ["ap"] },
    ],
  },
  {
    label: "Sell",
    items: [
      { title: "Sales orders", icon: Package, path: "sales-orders", roles: ["sales", "ar"] },
      { title: "Customer invoices", icon: FileText, path: "customer-invoices", roles: ["ar", "sales"] },
    ],
  },
  {
    label: "Money",
    items: [
      { title: "Matching", icon: ArrowLeftRight, path: "matching", roles: ["ap"] },
      { title: "Collections", icon: HandCoins, path: "collections", roles: ["ar"] },
      { title: "Disputes", icon: MessageSquareWarning, path: "disputes", roles: ["ap", "ar"] },
    ],
  },
  {
    label: "Setup",
    items: [
      { title: "Partners", icon: Users, path: "partners", roles: [] },
      { title: "Catalogue & stock", icon: Boxes, path: "catalogue", roles: ["buyer", "sales"] },
      { title: "Team & roles", icon: UserCog, path: "team", roles: [] },
    ],
  },
];

// What a platform admin sees: platform tasks only, never a company's business data.
export const PLATFORM_NAVIGATION: NavGroup[] = [
  { label: "Overview", items: [{ title: "Home", icon: Home, path: "" }] },
  {
    label: "Platform",
    items: [
      { title: "Demo requests", icon: Inbox, path: "demo-requests" },
      { title: "Companies", icon: Building2, path: "companies" },
      { title: "AI settings", icon: Sparkles, path: "ai-settings" },
    ],
  },
];

const FULL_VIEW = ["owner", "admin", "viewer"];

// The menu for one person: only the pages their roles work with (the server still checks every action).
// Viewers see everything read-only; a group with nothing left in it is hidden.
export function navigationFor(roles: string[]): NavGroup[] {
  if (roles.some((role) => FULL_VIEW.includes(role))) return NAVIGATION;
  return NAVIGATION
    .map((group) => ({ ...group, items: group.items.filter((item) => !item.roles || item.roles.some((r) => roles.includes(r))) }))
    .filter((group) => group.items.length > 0);
}
