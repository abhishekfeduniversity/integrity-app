import { cn } from "@/lib/utils";
import type { PolicyDoc } from "@/lib/types";

export function PolicyStatusBadge({ status }: { status: PolicyDoc["status"] }) {
  const styles = {
    ready: "bg-emerald-50 text-emerald-800 ring-emerald-200",
    processing: "bg-blue-50 text-blue-800 ring-blue-200",
    failed: "bg-red-50 text-red-800 ring-red-200",
  };
  const labels = { ready: "Ready", processing: "Processing", failed: "Failed" };
  return (
    <span className={cn("inline-flex rounded px-2 py-0.5 text-xs font-medium ring-1 ring-inset", styles[status] ?? "bg-muted ring-border")}>
      {labels[status] ?? status}
    </span>
  );
}

export function VerificationBadge({ status }: { status: string | undefined }) {
  return status === "official_source" ? (
    <span className="inline-flex whitespace-nowrap rounded border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-800">
      Official source
    </span>
  ) : (
    <span className="inline-flex whitespace-nowrap rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-900">
      Requires University verification
    </span>
  );
}

export function CurrencyBadge({ current }: { current: boolean }) {
  return current ? (
    <span className="inline-flex rounded bg-fu-navy/5 px-1.5 py-0.5 text-[11px] font-medium text-fu-navy">Current</span>
  ) : (
    <span className="inline-flex rounded border border-slate-300 bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">Superseded</span>
  );
}
