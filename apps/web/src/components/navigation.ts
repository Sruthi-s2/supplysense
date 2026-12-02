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
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

// The modules, grouped the way a business thinks about them. Items without a path are shown as "Soon".
export const NAVIGATION: NavGroup[] = [
  { label: "Overview", items: [{ title: "Home", icon: Home, path: "" }] },
  { label: "AI agents", items: [{ title: "Agent Studio", icon: Bot, path: "agents" }] },
  {
    label: "Buy",
    items: [
      { title: "Purchase orders", icon: ShoppingCart, path: "purchase-orders" },
      { title: "Supplier invoices", icon: FileText, path: "supplier-invoices" },
    ],
  },
  {
    label: "Sell",
    items: [
      { title: "Sales orders", icon: Package, path: "sales-orders" },
      { title: "Customer invoices", icon: FileText, path: "customer-invoices" },
    ],
  },
  {
    label: "Money",
    items: [
      { title: "Matching", icon: ArrowLeftRight, path: "matching" },
      { title: "Collections", icon: HandCoins, path: "collections" },
      { title: "Disputes", icon: MessageSquareWarning, path: "disputes" },
    ],
  },
  {
    label: "Setup",
    items: [
      { title: "Partners", icon: Users, path: "partners" },
      { title: "Catalogue & stock", icon: Boxes, path: "catalogue" },
      { title: "Team & roles", icon: UserCog, path: "team" },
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
