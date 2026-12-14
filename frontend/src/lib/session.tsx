"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { Meta, Role, User } from "@/lib/types";

interface SessionContextValue {
  user: User;
  meta: Meta;
  hasRole: (...roles: Role[]) => boolean;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children, fallback }: { children: ReactNode; fallback: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);

  const refreshUser = useCallback(async () => {
    const res = await api<{ user: User }>("/api/auth/me");
    setUser(res.user);
  }, []);

  useEffect(() => {
    Promise.all([api<{ user: User }>("/api/auth/me"), api<Meta>("/api/meta")])
      .then(([me, m]) => {
        setUser(me.user);
        setMeta(m);
      })
      .catch(() => {
        /* 401 is handled by the API client (redirect to sign-in) */
      });
  }, []);

  const logout = useCallback(async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      router.replace("/login");
      router.refresh();
    }
  }, [router]);

  if (!user || !meta) return <>{fallback}</>;
  const hasRole = (...roles: Role[]) => roles.includes(user.role);
  return (
    <SessionContext.Provider value={{ user, meta, hasRole, logout, refreshUser }}>{children}</SessionContext.Provider>
  );
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used within SessionProvider");
  return ctx;
}
