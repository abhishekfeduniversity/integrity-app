"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import {
  BarChart3,
  BookOpenText,
  ClipboardList,
  FileStack,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  PlusCircle,
  ScrollText,
  Settings,
  ShieldCheck,
  UserCog,
  Users,
} from "lucide-react";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { brand } from "@/lib/brand";
import { ROLE_LABELS } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  roles: Role[];
}

const NAV: { heading: string; items: NavItem[] }[] = [
  {
    heading: "Workspace",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, roles: ["educator", "integrity_officer", "admin"] },
      { href: "/cases/new", label: "New integrity case", icon: PlusCircle, roles: ["educator"] },
      { href: "/cases", label: "Case management", icon: ClipboardList, roles: ["educator", "integrity_officer"] },
      { href: "/evidence", label: "Evidence", icon: FileStack, roles: ["educator", "integrity_officer"] },
      { href: "/reports", label: "Reports", icon: FileText, roles: ["educator", "integrity_officer"] },
    ],
  },
  {
    heading: "Guidance",
    items: [
      { href: "/assistant", label: "AI assistant", icon: MessageSquareText, roles: ["educator", "integrity_officer", "admin"] },
      { href: "/policies", label: "Policy knowledge base", icon: BookOpenText, roles: ["educator", "integrity_officer", "admin"] },
    ],
  },
  {
    heading: "Administration",
    items: [
      { href: "/analytics", label: "Analytics", icon: BarChart3, roles: ["integrity_officer", "admin"] },
      { href: "/admin/users", label: "Users & roles", icon: Users, roles: ["admin"] },
      { href: "/admin/settings", label: "Settings", icon: Settings, roles: ["admin"] },
      { href: "/admin/audit", label: "Audit log", icon: ScrollText, roles: ["admin"] },
    ],
  },
];

function isActive(pathname: string, href: string) {
  if (href === "/cases") return pathname === "/cases" || (/^\/cases\/\d+/.test(pathname));
  return pathname === href || pathname.startsWith(`${href}/`);
}

function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user } = useSession();
  return (
    <nav aria-label="Main navigation" className="flex flex-col gap-5 px-3 py-4">
      {NAV.map((group) => {
        const items = group.items.filter((i) => i.roles.includes(user.role));
        if (!items.length) return null;
        return (
          <div key={group.heading}>
            <div className="px-2.5 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {group.heading}
            </div>
            <ul className="flex flex-col gap-0.5">
              {items.map((item) => {
                const active = isActive(pathname, item.href);
                const Icon = item.icon;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors",
                        active
                          ? "bg-sidebar-accent font-medium text-fu-navy shadow-[inset_3px_0_0_var(--fu-royal)]"
                          : "text-slate-700 hover:bg-slate-50 hover:text-fu-navy",
                      )}
                    >
                      <Icon className={cn("size-4", active ? "text-fu-royal" : "text-slate-500")} />
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function Logo() {
  return (
    <Link href="/dashboard" className="block px-5 pt-5 pb-4">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={brand.logo} alt="Federation University" width={168} height={44} className="h-11 w-auto" />
      <div className="mt-3 font-heading text-[13px] font-semibold leading-tight text-fu-navy">
        Academic Integrity
        <br />
        AI Assistant
      </div>
    </Link>
  );
}

function UserMenu() {
  const { user, logout } = useSession();
  const initials = user.full_name
    .replace(/\(.*\)/, "")
    .split(" ")
    .filter((p) => p && p[0] === p[0].toUpperCase() && !p.endsWith("."))
    .slice(0, 2)
    .map((p) => p[0])
    .join("");
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="flex items-center gap-2.5 rounded-md px-2 py-1.5 text-left hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-fu-blue"
        aria-label="Account menu"
      >
        <span className="flex size-8 items-center justify-center rounded-full bg-fu-navy text-xs font-semibold text-white">
          {initials || "U"}
        </span>
        <span className="hidden min-w-0 sm:block">
          <span className="block max-w-[220px] truncate text-sm font-medium text-fu-navy">
            {user.full_name.replace(/\s*\(.*\)$/, "")}
          </span>
          <span className="block text-xs text-muted-foreground">{ROLE_LABELS[user.role]}</span>
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            <div className="text-sm font-medium text-foreground">{user.email}</div>
            <div className="text-xs font-normal text-muted-foreground">{user.department}</div>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem render={<Link href="/account" />}>
          <UserCog className="size-4" /> Account & password
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => logout()}>
          <LogOut className="size-4" /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const { meta } = useSession();
  return (
    <div className="flex min-h-screen bg-background">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-sidebar-border bg-sidebar lg:flex">
        <Logo />
        <div className="mx-5 border-t border-sidebar-border" />
        <div className="flex-1 overflow-y-auto">
          <SidebarNav />
        </div>
        <div className="border-t border-sidebar-border px-5 py-3 text-[11px] leading-snug text-muted-foreground">
          <div className="flex items-center gap-1.5 font-medium text-slate-600">
            <ShieldCheck className="size-3.5 text-fu-mint-dark" /> Human review required
          </div>
          AI output is decision support only.
        </div>
      </aside>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className="w-72 p-0">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <Logo />
          <SidebarNav onNavigate={() => setOpen(false)} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="bg-fu-navy px-4 py-1.5 text-center text-[11px] text-white/85 sm:text-xs">
          {brand.disclaimer}
          {meta.demo_mode && " Demo environment with synthetic data."}
          {meta.ai_provider.name === "demo" && " AI provider: deterministic demo mode (no external AI)."}
        </div>
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-border bg-white/95 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2">
            <button
              className="rounded-md p-2 text-fu-navy hover:bg-slate-100 lg:hidden"
              onClick={() => setOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="size-5" />
            </button>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={brand.logo} alt="Federation University" className="h-7 w-auto lg:hidden" />
          </div>
          <UserMenu />
        </header>
        <main id="main" className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
        <footer className="border-t border-border bg-white px-6 py-3 text-xs text-muted-foreground">
          Federation University Australia · CRICOS 00103D · Academic Integrity AI Assistant (prototype). Automated
          analysis never establishes misconduct; decisions are made by authorised staff under University procedures.
        </footer>
      </div>
    </div>
  );
}
