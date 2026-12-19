import {
  BarChart3,
  Bot,
  Calculator,
  FileText,
  LayoutDashboard,
  Boxes,
  Menu,
  Percent,
  ScanLine,
  Settings,
  type LucideIcon,
} from "lucide-react";

export type NavItem = { href: string; label: string; icon: LucideIcon };

/** Sidebar on tablet/desktop. */
export const SIDEBAR: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/sales", label: "Sales & P&L", icon: BarChart3 },
  { href: "/invoices", label: "Invoices", icon: FileText },
  { href: "/inventory", label: "Inventory", icon: Boxes },
  { href: "/scan", label: "Scan invoice", icon: ScanLine },
  { href: "/assistant", label: "Assistant", icon: Bot },
  { href: "/calculator", label: "GST calculator", icon: Calculator },
  { href: "/rates", label: "GST rates", icon: Percent },
  { href: "/settings", label: "Settings", icon: Settings },
];

/** Bottom tab bar on phones. "More" holds the rest. */
export const TABS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/sales", label: "Sales", icon: BarChart3 },
  { href: "/scan", label: "Scan", icon: ScanLine },
  { href: "/assistant", label: "Assistant", icon: Bot },
  { href: "/more", label: "More", icon: Menu },
];

export const MORE: NavItem[] = [
  { href: "/invoices", label: "Invoices", icon: FileText },
  { href: "/inventory", label: "Inventory", icon: Boxes },
  { href: "/calculator", label: "GST calculator", icon: Calculator },
  { href: "/rates", label: "GST rates", icon: Percent },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function isActive(pathname: string, href: string): boolean {
  if (href === "/more") return MORE.some((m) => pathname.startsWith(m.href)) || pathname === "/more";
  return pathname === href || pathname.startsWith(`${href}/`);
}
