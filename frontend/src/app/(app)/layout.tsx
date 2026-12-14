"use client";

import type { ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { SessionProvider } from "@/lib/session";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <SessionProvider
      fallback={
        <div className="flex min-h-screen items-center justify-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> Loading your workspace…
        </div>
      }
    >
      <AppShell>{children}</AppShell>
    </SessionProvider>
  );
}
