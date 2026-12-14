"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpenText,
  CheckCircle2,
  CircleHelp,
  ExternalLink,
  FileSearch,
  Info,
  ListChecks,
  Loader2,
  Scale,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { BasisBadge, SeverityBadge, StrengthBadge } from "@/components/badges";
import { Notice, Panel } from "@/components/page";
import { api } from "@/lib/api";
import { AI_REPORT_DISCLAIMER } from "@/lib/brand";
import { formatDate, percent } from "@/lib/format";
import type { Analysis, Citation, Finding } from "@/lib/types";
import { cn } from "@/lib/utils";

const ANALYSER_LABELS: Record<string, string> = {
  text_overlap_sources: "Text overlap with supplied sources",
  collusion_comparison: "Comparison with other students' submissions",
  duplicate_submission: "Comparison with the student's prior work",
  citations: "Citation and reference-list consistency",
  ai_artefacts: "AI/chat-tool text artefacts",
  document_metadata: "Document metadata",
  authorship_consistency: "Consistency with prior work (stylometric)",
  ai_use_conditions: "AI-use conditions vs declaration",
  similarity_report: "Uploaded similarity report",
};

function KeyChip({ k }: { k: string }) {
  const isPolicy = k.startsWith("P");
  return (
    <a href={`#${isPolicy ? "policy" : "finding"}-${k}`}
      className={cn("inline-flex items-center rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold ring-1 ring-inset hover:underline",
        isPolicy ? "bg-blue-50 text-fu-royal ring-blue-200" : "bg-slate-100 text-fu-navy ring-slate-300")}>
      {k}
    </a>
  );
}

function Keys({ keys }: { keys: string[] }) {
  if (!keys.length) return null;
  return <span className="inline-flex flex-wrap gap-1">{keys.map((k) => <KeyChip key={k} k={k} />)}</span>;
}

function SectionTitle({ n, children, icon }: { n: number; children: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <span className="flex items-center gap-2">
      <span className="flex size-5 items-center justify-center rounded bg-fu-navy text-[11px] font-semibold text-white">{n}</span>
      {icon}
      {children}
    </span>
  );
}

function Excerpt({ text, label, tone = "submission" }: { text: string; label: string; tone?: "submission" | "source" }) {
  return (
    <figure className={cn("rounded border-l-4 bg-white px-3 py-2", tone === "submission" ? "border-fu-royal" : "border-fu-purple")}>
      <figcaption className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</figcaption>
      <blockquote className="text-[13px] leading-relaxed text-slate-800">
        <mark className="evidence-highlight">{text}</mark>
      </blockquote>
    </figure>
  );
}

function FindingCard({ f }: { f: Finding }) {
  const [expanded, setExpanded] = useState(false);
  const refs = expanded ? f.evidence_refs : f.evidence_refs.slice(0, 2);
  return (
    <article id={`finding-${f.key}`} className="scroll-mt-24 rounded-md border border-border bg-white">
      <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2.5">
        <span className="font-mono text-xs font-semibold text-fu-navy">{f.key}</span>
        <SeverityBadge severity={f.severity} />
        <BasisBadge basis={f.evidence_basis} />
        <span className="rounded bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-fu-navy">{f.category_label}</span>
        <span className="ml-auto text-[11px] text-muted-foreground">{ANALYSER_LABELS[f.analyser] ?? f.analyser.replace(/_/g, " ")}</span>
      </header>
      <div className="px-4 py-3">
        <h4 className="text-sm font-semibold text-fu-navy">{f.title}</h4>
        <p className="mt-1 text-sm leading-relaxed text-slate-700">{f.detail}</p>
        {refs.length > 0 && (
          <div className="mt-3 flex flex-col gap-3">
            {refs.map((r, i) => (
              <div key={i} className="rounded-md bg-muted/50 p-2.5">
                <div className={cn("grid gap-2", r.comparison_excerpt && "lg:grid-cols-2")}>
                  <Excerpt text={r.excerpt} label={`${r.label ? `${r.label} · ` : ""}${r.filename}`} />
                  {r.comparison_excerpt && <Excerpt text={r.comparison_excerpt} label={`Matches · ${r.comparison_filename}`} tone="source" />}
                </div>
                {(r.words || r.quoted !== undefined || r.status) && (
                  <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
                    {r.words !== undefined && <span>{r.words} words</span>}
                    {r.exact_ratio !== undefined && <span>{percent(r.exact_ratio)} verbatim</span>}
                    {r.quoted !== undefined && <span>{r.quoted ? "In quotation marks" : "Not quoted"}</span>}
                    {r.citation_nearby !== undefined && <span>{r.citation_nearby ? `Citation nearby: ${r.citation_nearby}` : "No nearby citation"}</span>}
                    {r.status && <span>Verification: {r.status.replace(/_/g, " ")}</span>}
                    {r.matched_title && <span>Closest record: “{r.matched_title}”</span>}
                  </div>
                )}
              </div>
            ))}
            {f.evidence_refs.length > 2 && (
              <button className="self-start text-xs font-medium text-fu-royal hover:underline" onClick={() => setExpanded(!expanded)}>
                {expanded ? "Show fewer" : `Show all ${f.evidence_refs.length} evidence excerpts`}
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

export function PolicyCitationCard({ c }: { c: Citation }) {
  const [open, setOpen] = useState(false);
  return (
    <article id={`policy-${c.key}`} className="scroll-mt-24 rounded-md border border-border bg-white px-4 py-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <KeyChip k={c.key} />
            <span className="text-sm font-semibold text-fu-navy">{c.policy_title}</span>
            {c.policy_code && <span className="font-mono text-xs text-muted-foreground">{c.policy_code}</span>}
            <span className="text-xs text-muted-foreground">{c.version_label}</span>
            {!c.is_current && <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-900">Superseded version</span>}
            {c.verification_status === "requires_verification" && (
              <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-900">Requires verification</span>
            )}
          </div>
          <div className="mt-0.5 text-xs text-slate-600">
            {[c.section, c.clause && `Activity ${c.clause}`, c.page && `page ${c.page}`].filter(Boolean).join(" · ")}
          </div>
        </div>
        <div className="flex gap-3 text-xs">
          <Link href={`/policies/${c.document_id}`} className="font-medium text-fu-royal hover:underline">Knowledge base</Link>
          {c.source_url && (
            <a href={c.source_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-fu-royal hover:underline">
              Official source <ExternalLink className="size-3" />
            </a>
          )}
        </div>
      </div>
      <p className={cn("mt-2 whitespace-pre-line text-[13px] leading-relaxed text-slate-700", !open && "line-clamp-4")}>{c.excerpt}</p>
      <button className="mt-1 text-xs font-medium text-fu-royal hover:underline" onClick={() => setOpen(!open)}>
        {open ? "Show less" : "Show full excerpt"}
      </button>
    </article>
  );
}

const VERIFY_UI: Record<string, { label: string; icon: typeof CheckCircle2; className: string }> = {
  verified: { label: "Verified", icon: CheckCircle2, className: "text-emerald-700" },
  partial_match: { label: "Partial match", icon: CircleHelp, className: "text-amber-700" },
  not_found: { label: "Could not be verified", icon: XCircle, className: "text-red-700" },
  error: { label: "Service unavailable", icon: AlertTriangle, className: "text-slate-600" },
  not_checked: { label: "Not checked", icon: Info, className: "text-slate-500" },
};

export function useAnalysis(analysisId: number | null) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!analysisId) return;
    let timer: ReturnType<typeof setTimeout>;
    let cancelled = false;
    const load = async () => {
      try {
        const a = await api<Analysis>(`/api/analyses/${analysisId}`);
        if (cancelled) return;
        setAnalysis(a);
        if (a.status === "queued" || a.status === "running") timer = setTimeout(load, 1500);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Unable to load analysis.");
      }
    };
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [analysisId]);
  return { analysis, error };
}

export function AnalysisView({ analysis }: { analysis: Analysis }) {
  if (analysis.status === "queued" || analysis.status === "running") {
    return (
      <Panel>
        <div className="flex flex-col items-center gap-3 py-10 text-center">
          <Loader2 className="size-8 animate-spin text-fu-royal" />
          <div className="font-heading text-lg font-semibold text-fu-navy">Analysing evidence…</div>
          <p className="max-w-lg text-sm text-muted-foreground">
            Extracting and comparing documents, checking citations and references, and retrieving relevant Federation
            University policy sections. This usually takes a few seconds.
          </p>
        </div>
      </Panel>
    );
  }
  if (analysis.status === "failed" || !analysis.report) {
    return <Notice tone="warning" title="The analysis could not be completed">{analysis.error ?? "Unknown error."} You can run it again.</Notice>;
  }
  const r = analysis.report;
  const findings = analysis.findings ?? [];
  const citations = analysis.citations ?? [];
  const byKey = Object.fromEntries(findings.map((f) => [f.key, f]));

  return (
    <div className="flex flex-col gap-5">
      <Notice tone="purple" icon={<ShieldAlert className="size-4" />} title="AI-generated decision support">
        {AI_REPORT_DISCLAIMER}
      </Notice>

      <div className="flex flex-wrap gap-x-6 gap-y-1 rounded-md border border-border bg-white px-4 py-2.5 text-xs text-slate-600">
        <span>Analysis #{analysis.id} · completed {formatDate(analysis.completed_at, true)}</span>
        <span>Generator: <strong className="font-medium text-fu-navy">{r.generated_by === "demo-synthesiser" ? "Deterministic demo synthesiser (no LLM)" : r.generated_by}</strong></span>
        <span>Retrieval: {analysis.embedding_provider} embeddings + full-text</span>
        {analysis.policy_versions?.length ? <span>Policies: {analysis.policy_versions.join("; ")}</span> : null}
      </div>

      <Panel title={<SectionTitle n={1}>Case overview</SectionTitle>}>
        <p className="text-sm leading-relaxed text-slate-800">{r.case_overview}</p>
        {analysis.analysers_run?.length ? (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {analysis.analysers_run.map((a) => (
              <span key={a} className="rounded border border-border bg-muted/50 px-2 py-0.5 text-[11px] text-slate-600">✓ {ANALYSER_LABELS[a] ?? a}</span>
            ))}
          </div>
        ) : null}
      </Panel>

      <Panel title={<SectionTitle n={2}>Submitted evidence summary</SectionTitle>} bodyClassName="p-0">
        <table className="w-full text-sm">
          <tbody>
            {r.evidence_summary.map((e) => (
              <tr key={e.evidence_file_id} className="border-t border-border first:border-0">
                <td className="px-5 py-2.5 font-medium">{e.filename}</td>
                <td className="px-3 py-2.5 text-slate-600">{e.role}</td>
                <td className="px-5 py-2.5 text-xs text-muted-foreground">{e.summary}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {analysis.overlap_summary && analysis.overlap_summary.length > 0 && (
          <div className="border-t border-border px-5 py-3">
            <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Overlap with supplied documents only</div>
            <div className="flex flex-col gap-2">
              {analysis.overlap_summary.map((o, i) => (
                <div key={i} className="grid items-center gap-2 text-sm sm:grid-cols-[minmax(0,1fr)_200px_auto]">
                  <span className="truncate">{o.comparison_filename} <span className="text-xs text-muted-foreground">({o.relation})</span></span>
                  <div className="h-2 overflow-hidden rounded bg-slate-200" aria-label={`${percent(o.coverage)} overlap`}>
                    <div className="h-full bg-fu-purple" style={{ width: `${Math.min(100, o.coverage * 100)}%` }} />
                  </div>
                  <span className="text-xs text-slate-600">{percent(o.coverage)} of words · {o.passages} passages · {o.unacknowledged_passages} unacknowledged</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </Panel>

      <Panel title={<SectionTitle n={3}>Potential misconduct categories</SectionTitle>}
        description="Indicator strength reflects the automated findings only. It is not a likelihood that misconduct occurred.">
        <div className="grid gap-3 lg:grid-cols-2">
          {r.category_assessments.map((c) => (
            <div key={c.category} className="rounded-md border border-border p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-semibold text-fu-navy">{c.label}</div>
                <StrengthBadge strength={c.indicator_strength} />
              </div>
              <div className="mt-0.5 text-xs text-muted-foreground">{c.raised_by_educator ? "Raised by educator" : "Identified by automated checks"}</div>
              <p className="mt-2 text-sm text-slate-700">{c.summary}</p>
              <div className="mt-3 flex flex-col gap-1.5 text-xs">
                {c.supporting_finding_keys.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-muted-foreground">Supporting findings:</span><Keys keys={c.supporting_finding_keys} />
                  </div>
                )}
                {c.policy_keys.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5"><span className="text-muted-foreground">Relevant policy:</span><Keys keys={c.policy_keys} /></div>
                )}
              </div>
            </div>
          ))}
        </div>
      </Panel>

      <Panel title={<SectionTitle n={4}>Specific observations</SectionTitle>}
        description="Each observation is classified so that verified facts are not confused with interpretations.">
        <ul className="flex flex-col divide-y divide-border">
          {r.observations.map((o, i) => (
            <li key={i} className="flex flex-col gap-1.5 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-start sm:gap-4">
              <div className="w-48 shrink-0"><BasisBadge basis={o.basis} /></div>
              <p className="flex-1 text-sm text-slate-800">{o.statement}</p>
              <Keys keys={o.finding_keys} />
            </li>
          ))}
        </ul>
      </Panel>

      <Panel title={<SectionTitle n={5} icon={<FileSearch className="size-4 text-fu-blue" />}>Highlighted evidence</SectionTitle>}
        description="Every finding links to the exact text in the uploaded evidence.">
        {findings.length ? (
          <div className="flex flex-col gap-3">{findings.map((f) => <FindingCard key={f.key} f={f} />)}</div>
        ) : <p className="text-sm text-muted-foreground">The automated checks produced no findings for the evidence supplied.</p>}
      </Panel>

      {analysis.reference_checks && analysis.reference_checks.length > 0 && (
        <Panel title={<span className="flex items-center gap-2"><ListChecks className="size-4 text-fu-blue" /> Reference verification details</span>}
          description="References are checked against Crossref metadata. 'Could not be verified' is not evidence that a source is fabricated." bodyClassName="p-0">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                <tr><th className="px-5 py-2 font-medium">#</th><th className="px-3 py-2 font-medium">Reference (as written)</th><th className="px-3 py-2 font-medium">Result</th><th className="px-5 py-2 font-medium">Notes</th></tr>
              </thead>
              <tbody>
                {analysis.reference_checks.map((ref) => {
                  const ui = VERIFY_UI[ref.verification.status] ?? VERIFY_UI.not_checked;
                  const Icon = ui.icon;
                  return (
                    <tr key={`${ref.submission_file_id}-${ref.index}`} className="border-t border-border align-top">
                      <td className="px-5 py-2.5 text-xs text-muted-foreground">{ref.index}</td>
                      <td className="px-3 py-2.5 text-[13px]">{ref.raw}</td>
                      <td className={cn("px-3 py-2.5 text-xs font-medium whitespace-nowrap", ui.className)}>
                        <span className="inline-flex items-center gap-1"><Icon className="size-3.5" /> {ui.label}</span>
                      </td>
                      <td className="px-5 py-2.5 text-xs text-slate-600">
                        {ref.verification.matched_title && <div>Closest: “{ref.verification.matched_title}” ({ref.verification.matched_year ?? "n.d."})</div>}
                        {ref.verification.note}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      <Panel title={<SectionTitle n={6} icon={<BookOpenText className="size-4 text-fu-blue" />}>Relevant policy references</SectionTitle>}
        description="Retrieved from the policy knowledge base. The reviewer must confirm relevance; the assistant does not describe requirements beyond this text.">
        {citations.length ? (
          <div className="flex flex-col gap-3">
            {citations.map((c) => {
              const rel = r.policy_references.find((p) => p.key === c.key);
              return (
                <div key={c.key}>
                  {rel && <div className="mb-1 text-xs text-muted-foreground">{rel.relevance}</div>}
                  <PolicyCitationCard c={c} />
                </div>
              );
            })}
          </div>
        ) : <p className="text-sm text-muted-foreground">No policy sections were retrieved.</p>}
      </Panel>

      <Panel title={<SectionTitle n={7}>Evidence supporting each concern</SectionTitle>}
        description="The findings relied on for each potential concern, with their evidential basis.">
        <div className="flex flex-col gap-4">
          {r.category_assessments.map((c) => (
            <div key={c.category}>
              <div className="mb-1.5 text-sm font-semibold text-fu-navy">{c.label}</div>
              {c.supporting_finding_keys.length ? (
                <ul className="flex flex-col gap-1.5">
                  {c.supporting_finding_keys.map((k) => byKey[k] && (
                    <li key={k} className="flex flex-wrap items-center gap-2 text-sm text-slate-700">
                      <KeyChip k={k} /> <BasisBadge basis={byKey[k].evidence_basis} /> <span>{byKey[k].title}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-muted-foreground">No automated findings support this category; rely on the educator&apos;s documented observations and further evidence.</p>}
            </div>
          ))}
        </div>
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title={<SectionTitle n={8} icon={<Scale className="size-4 text-fu-blue" />}>Alternative explanations</SectionTitle>}>
          {r.alternative_explanations.length ? (
            <ul className="flex flex-col gap-2.5">
              {r.alternative_explanations.map((a, i) => (
                <li key={i} className="flex gap-2 text-sm text-slate-700">
                  <span className="mt-2 size-1.5 shrink-0 rounded-full bg-fu-blue" />
                  <span>{a.explanation} <Keys keys={a.finding_keys} /></span>
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted-foreground">None identified.</p>}
        </Panel>
        <Panel title={<SectionTitle n={9}>Missing information</SectionTitle>}>
          {r.missing_information.length ? (
            <ul className="flex flex-col gap-2.5">
              {r.missing_information.map((m, i) => (
                <li key={i} className="flex gap-2 text-sm text-slate-700"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" /> {m}</li>
              ))}
            </ul>
          ) : <p className="text-sm text-muted-foreground">No gaps were identified by the automated checks.</p>}
        </Panel>
      </div>

      <Panel title={<SectionTitle n={10}>Confidence and limitations</SectionTitle>}>
        <div className="mb-3 flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Confidence in the automated findings:</span>
          <span className={cn("rounded px-2 py-0.5 text-xs font-semibold uppercase",
            r.confidence.level === "low" ? "bg-slate-100 text-slate-700" : "bg-blue-50 text-blue-800")}>{r.confidence.level}</span>
        </div>
        <p className="text-sm text-slate-700">{r.confidence.rationale}</p>
        <ul className="mt-3 flex flex-col gap-1.5 border-t border-border pt-3">
          {r.limitations.map((l, i) => <li key={i} className="flex gap-2 text-sm text-slate-600"><Info className="mt-0.5 size-4 shrink-0 text-slate-400" /> {l}</li>)}
        </ul>
        {r.validation_notes.length > 0 && (
          <div className="mt-3 rounded bg-muted/60 p-3 text-xs text-slate-600">
            <div className="font-semibold">Output validation</div>
            {r.validation_notes.map((n, i) => <div key={i}>{n}</div>)}
          </div>
        )}
      </Panel>

      <Panel title={<SectionTitle n={11}>Suggested next steps for the educator</SectionTitle>}>
        <ol className="flex flex-col gap-2">
          {r.next_steps.map((s, i) => (
            <li key={i} className="flex gap-3 text-sm text-slate-800">
              <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary text-[11px] font-semibold text-fu-navy">{i + 1}</span>
              <span>{s}</span>
            </li>
          ))}
        </ol>
      </Panel>
    </div>
  );
}
