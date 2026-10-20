import { Bot, Inbox, Library, type LucideIcon, ScrollText, Settings2 } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  match: (path: string) => boolean;
}

export const NAV: NavItem[] = [
  { href: "/", label: "Agents", icon: Bot, match: (p) => p === "/" || p.startsWith("/agents") },
  { href: "/skills", label: "Skills library", icon: Library, match: (p) => p.startsWith("/skills") },
  { href: "/approvals", label: "Approvals", icon: Inbox, match: (p) => p.startsWith("/approvals") },
  { href: "/activity", label: "Activity", icon: ScrollText, match: (p) => p.startsWith("/activity") },
  { href: "/settings", label: "Settings", icon: Settings2, match: (p) => p.startsWith("/settings") },
];
