import { cn } from "@/lib/utils";

const STATUS_STYLES: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700 ring-slate-300",
  submitted: "bg-blue-50 text-blue-800 ring-blue-200",
  awaiting_review: "bg-indigo-50 text-indigo-800 ring-indigo-200",
  additional_information_required: "bg-amber-50 text-amber-900 ring-amber-300",
  under_investigation: "bg-purple-50 text-[#7d127a] ring-purple-200",
  referred: "bg-orange-50 text-orange-800 ring-orange-200",
  resolved: "bg-emerald-50 text-emerald-800 ring-emerald-200",
  closed: "bg-zinc-100 text-zinc-600 ring-zinc-300",
};

const STATUS_DOTS: Record<string, string> = {
  draft: "bg-slate-400",
  submitted: "bg-blue-600",
  awaiting_review: "bg-indigo-600",
  additional_information_required: "bg-amber-500",
  under_investigation: "bg-[#7d127a]",
  referred: "bg-orange-500",
  resolved: "bg-emerald-600",
  closed: "bg-zinc-400",
};

export function StatusBadge({ status, label, className }: { status: string; label: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-xs font-medium ring-1 ring-inset whitespace-nowrap",
        STATUS_STYLES[status] ?? "bg-muted text-foreground ring-border",
        className,
      )}
    >
      <span className={cn("size-1.5 rounded-full", STATUS_DOTS[status] ?? "bg-current")} aria-hidden />
      {label}
    </span>
  );
}

const STAGE_STYLES: Record<string, string> = {
  potential_concern: "text-slate-700 border-slate-300",
  allegation_under_review: "text-blue-800 border-blue-300",
  formal_investigation: "text-[#7d127a] border-purple-300",
  finding_recorded: "text-red-800 border-red-300",
  no_finding: "text-emerald-800 border-emerald-300",
};

export function StageBadge({ stage, label }: { stage: string; label: string }) {
  return (
    <span className={cn("inline-flex items-center rounded border bg-white px-2 py-0.5 text-xs font-medium",
      STAGE_STYLES[stage] ?? "border-border")}>
      {label}
    </span>
  );
}

const SEVERITY_STYLES: Record<string, string> = {
  informational: "bg-slate-100 text-slate-700",
  low: "bg-sky-50 text-sky-800",
  moderate: "bg-amber-50 text-amber-900",
  significant: "bg-red-50 text-red-800",
};

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span className={cn("rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
      SEVERITY_STYLES[severity] ?? "bg-muted")}>
      {severity}
    </span>
  );
}

export const BASIS_LABELS: Record<string, string> = {
  verified_observation: "Verified observation",
  possible_interpretation: "Possible interpretation",
  unsupported_assumption: "Unsupported assumption",
};

const BASIS_STYLES: Record<string, string> = {
  verified_observation: "border-emerald-300 text-emerald-800 bg-emerald-50",
  possible_interpretation: "border-amber-300 text-amber-900 bg-amber-50",
  unsupported_assumption: "border-red-300 text-red-800 bg-red-50",
};

export function BasisBadge({ basis }: { basis: string }) {
  return (
    <span className={cn("rounded border px-1.5 py-0.5 text-[11px] font-medium", BASIS_STYLES[basis])}>
      {BASIS_LABELS[basis] ?? basis}
    </span>
  );
}

const STRENGTH_STYLES: Record<string, string> = {
  no_indicators_found: "bg-slate-100 text-slate-700",
  limited: "bg-sky-50 text-sky-800",
  moderate: "bg-amber-50 text-amber-900",
  substantial: "bg-red-50 text-red-800",
};

export function StrengthBadge({ strength }: { strength: string }) {
  return (
    <span className={cn("rounded px-2 py-0.5 text-xs font-medium", STRENGTH_STYLES[strength])}>
      {strength === "no_indicators_found" ? "No indicators found" : `${strength[0].toUpperCase()}${strength.slice(1)} indicators`}
    </span>
  );
}

export function SampleBadge() {
  return (
    <span className="rounded border border-dashed border-slate-400 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
      Sample
    </span>
  );
}
