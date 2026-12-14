"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2, LockKeyhole, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, Notice } from "@/components/page";
import { api, errorMessage } from "@/lib/api";
import { brand } from "@/lib/brand";
import { ROLE_LABELS } from "@/lib/format";

interface DemoAccount {
  role: string;
  email: string;
  password: string;
  name: string;
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState<DemoAccount[]>([]);

  useEffect(() => {
    api<{ enabled: boolean; accounts: DemoAccount[] }>("/api/auth/demo-accounts")
      .then((r) => setDemo(r.accounts))
      .catch(() => setDemo([]));
  }, []);

  async function signIn(e?: React.FormEvent, creds?: { email: string; password: string }) {
    e?.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/api/auth/login", { body: creds ?? { email, password } });
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard");
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="w-full max-w-sm">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={brand.logo} alt="Federation University" className="h-12 w-auto" />
      <h1 className="mt-8 text-2xl font-semibold text-fu-navy">Sign in</h1>
      <p className="mt-1 text-sm text-muted-foreground">Academic Integrity AI Assistant · Staff access</p>

      {params.get("expired") && (
        <div className="mt-5">
          <Notice tone="warning">Your session has ended. Please sign in again.</Notice>
        </div>
      )}

      <form onSubmit={signIn} className="mt-6 flex flex-col gap-4" noValidate>
        <Field label="Staff email" htmlFor="email" required>
          <Input id="email" type="email" autoComplete="username" value={email}
            onChange={(e) => setEmail(e.target.value)} required className="h-10 bg-white" />
        </Field>
        <Field label="Password" htmlFor="password" required>
          <Input id="password" type="password" autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} required className="h-10 bg-white" />
        </Field>
        {error && <p role="alert" className="text-sm font-medium text-red-700">{error}</p>}
        <Button type="submit" size="lg" className="h-10" disabled={busy || !email || !password}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : <LockKeyhole className="size-4" />} Sign in
        </Button>
      </form>

      {demo.length > 0 && (
        <div className="mt-8 rounded-md border border-dashed border-slate-300 bg-white p-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Demo accounts</div>
          <p className="mt-1 text-xs text-muted-foreground">
            Synthetic data only. Disable with <code className="font-mono">DEMO_MODE=false</code>.
          </p>
          <ul className="mt-3 flex flex-col gap-2">
            {demo.map((a) => (
              <li key={a.email} className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="text-sm font-medium text-fu-navy">{ROLE_LABELS[a.role]}</div>
                  <div className="truncate font-mono text-[11px] text-muted-foreground">
                    {a.email} · {a.password}
                  </div>
                </div>
                <Button size="sm" variant="outline" disabled={busy}
                  onClick={() => signIn(undefined, { email: a.email, password: a.password })}>
                  Use
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="flex items-center justify-center bg-white px-6 py-12">
        <Suspense>
          <LoginForm />
        </Suspense>
      </div>
      <div className="relative hidden flex-col justify-between overflow-hidden bg-fu-navy p-12 text-white lg:flex">
        <div aria-hidden className="absolute -right-24 -top-24 size-[28rem] rounded-full border-[56px] border-white/[0.04]" />
        <div aria-hidden className="absolute -bottom-40 left-10 size-[22rem] rounded-full border-[40px] border-fu-royal/20" />
        <div className="relative text-xs font-medium uppercase tracking-[0.2em] text-fu-mint">
          Learning &amp; Teaching · Academic Integrity
        </div>
        <div className="relative max-w-lg">
          <h2 className="text-3xl font-semibold leading-tight">
            Structured, transparent and evidence-based support for academic integrity concerns.
          </h2>
          <ul className="mt-8 space-y-4 text-sm text-white/85">
            {[
              "Document concerns and evidence in a consistent, auditable workflow.",
              "Automated analysis that is traceable to the evidence and to University policy.",
              "Clear separation between a concern, an allegation, an investigation and a finding.",
            ].map((t) => (
              <li key={t} className="flex gap-3">
                <ShieldCheck className="mt-0.5 size-4 shrink-0 text-fu-mint" /> {t}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative max-w-lg text-xs leading-relaxed text-white/60">
          This assistant supports, and does not replace, professional judgement. It never determines that misconduct
          occurred or applies penalties. {brand.disclaimer}
        </p>
      </div>
    </div>
  );
}
