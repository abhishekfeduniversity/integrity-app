"use client";

import Link from "next/link";
import { useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle,
  Check,
  FileDown,
  Gavel,
  Loader2,
  Lock,
  MessageSquare,
  Pencil,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { PolicyCitationCard, useAnalysis } from "@/components/analysis-view";
import { SampleBadge, StageBadge, StatusBadge, StrengthBadge } from "@/components/badges";
import { EvidenceUploader } from "@/components/evidence-uploader";
import { EmptyState, ErrorState, Field, KeyValue, Loading, NativeSelect, Notice, PageHeader, Panel } from "@/components/page";
import { api, errorMessage } from "@/lib/api";
import { actionLabel, formatDate, relativeTime, ROLE_LABELS } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Analysis, AuditEntry, CaseDetail, Comment, Evidence, ReportFile, StatusHistory, UserRef } from "@/lib/types";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";

const STAGES = [
  { key: "potential_concern", label: "Potential concern", hint: "Draft, not yet reported" },
  { key: "allegation_under_review", label: "Allegation submitted", hint: "Awaiting officer review" },
  { key: "formal_investigation", label: "Formal investigation", hint: "Under investigation / referred" },
  { key: "outcome", label: "Authorised outcome", hint: "Decision recorded by officer" },
];

function StageTracker({ stage, outcomeLabel }: { stage: string; outcomeLabel: string | null }) {
  const idx = stage === "finding_recorded" || stage === "no_finding" ? 3 : STAGES.findIndex((s) => s.key === stage);
  return (
    <ol className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-border bg-border md:grid-cols-4" aria-label="Procedural stage">
      {STAGES.map((s, i) => {
        const done = i < idx;
        const current = i === idx;
        return (
          <li key={s.key} className={cn("flex items-start gap-2.5 bg-white px-4 py-3", current && "bg-accent")}>
            <span className={cn("mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold",
              done ? "bg-fu-mint-dark text-white" : current ? "bg-fu-navy text-white" : "bg-slate-200 text-slate-500")}>
              {done ? <Check className="size-3" /> : i + 1}
            </span>
            <div className="min-w-0">
              <div className={cn("text-sm font-medium", current ? "text-fu-navy" : done ? "text-slate-700" : "text-slate-500")}>
                {i === 3 && current && outcomeLabel ? outcomeLabel : s.label}
              </div>
              <div className="text-xs text-muted-foreground">{s.hint}</div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function StatusChangeDialog({ c, open, onOpenChange, onDone }: { c: CaseDetail; open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const { meta } = useSession();
  const allowed = (c.permissions?.allowed_transitions ?? []).filter((s) => s !== "resolved" || c.outcome);
  const [status, setStatus] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const needsNote = status === "additional_information_required";
  async function save() {
    setBusy(true);
    try {
      await api(`/api/cases/${c.id}/status`, { body: { status, note: note.trim() || null } });
      toast.success(`Status changed to ${meta.statuses[status]}.`);
      onOpenChange(false);
      setStatus("");
      setNote("");
      onDone();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Change official case status</DialogTitle>
          <DialogDescription>Current status: {c.status_label}. Changes are recorded in the status history and audit log.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          <Field label="New status" htmlFor="new-status" required
            hint={!c.outcome ? "To resolve the case, record the authorised outcome instead." : undefined}>
            <NativeSelect id="new-status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="" disabled>Select a status…</option>
              {allowed.map((s) => <option key={s} value={s}>{meta.statuses[s]}</option>)}
            </NativeSelect>
          </Field>
          <Field label={needsNote ? "Information required (shared with the educator)" : "Note"} htmlFor="status-note" required={needsNote}>
            <Textarea id="status-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} className="bg-white" />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={save} disabled={busy || !status || (needsNote && !note.trim())}>
            {busy && <Loader2 className="size-4 animate-spin" />} Update status
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function DecisionDialog({ c, open, onOpenChange, onDone }: { c: CaseDetail; open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const { meta } = useSession();
  const [outcome, setOutcome] = useState(c.outcome ?? "");
  const [rationale, setRationale] = useState(c.outcome_rationale ?? "");
  const [actions, setActions] = useState(c.outcome_actions ?? "");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    try {
      await api(`/api/cases/${c.id}/decision`, { body: { outcome, rationale, actions: actions.trim() || null, confirm_human_review: confirm } });
      toast.success("Authorised outcome recorded.");
      onOpenChange(false);
      onDone();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Record authorised outcome</DialogTitle>
          <DialogDescription>
            Record the decision made by the authorised decision-maker under the applicable University procedure. The system does
            not suggest outcomes or penalties.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-4">
          <Field label="Outcome" htmlFor="outcome" required>
            <NativeSelect id="outcome" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="" disabled>Select the outcome…</option>
              {Object.entries(meta.outcomes).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </NativeSelect>
          </Field>
          <Field label="Decision rationale" htmlFor="rationale" required hint="Summarise the evidence considered and the student's response.">
            <Textarea id="rationale" rows={4} value={rationale} onChange={(e) => setRationale(e.target.value)} className="bg-white" />
          </Field>
          <Field label="Actions / sanctions recorded (as determined under the procedure)" htmlFor="actions">
            <Textarea id="actions" rows={2} value={actions} onChange={(e) => setActions(e.target.value)} className="bg-white" />
          </Field>
          <label className="flex items-start gap-2.5 rounded-md border border-border bg-muted/40 p-3 text-sm">
            <input type="checkbox" className="mt-0.5 size-4 accent-[var(--fu-navy)]" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
            <span>I confirm this decision was made through human review under the applicable University procedure, the student was
              given an opportunity to respond, and it does not rely solely on automated analysis.</span>
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={save} disabled={busy || !outcome || rationale.trim().length < 10 || !confirm}>
            {busy ? <Loader2 className="size-4 animate-spin" /> : <Gavel className="size-4" />} Record outcome
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function CommentsTab({ c }: { c: CaseDetail }) {
  const { user } = useSession();
  const { data, error, loading, reload } = useApi(() => api<Comment[]>(`/api/cases/${c.id}/comments`), [c.id]);
  const [body, setBody] = useState("");
  const [visibility, setVisibility] = useState<"shared" | "officers_only">(user.role === "integrity_officer" ? "officers_only" : "shared");
  const [busy, setBusy] = useState(false);
  async function add() {
    setBusy(true);
    try {
      await api(`/api/cases/${c.id}/comments`, { body: { body, visibility } });
      setBody("");
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Panel title="Comments" description={user.role === "integrity_officer"
      ? "Officer-only comments are never shown to the educator." : "Comments are visible to Academic Integrity Officers handling this case."}>
      {error ? <ErrorState message={error} onRetry={reload} /> : loading && !data ? <Loading /> : (
        <div className="flex flex-col gap-3">
          {!data?.length && <p className="text-sm text-muted-foreground">No comments yet.</p>}
          {data?.map((cm) => (
            <div key={cm.id} className={cn("rounded-md border px-4 py-3", cm.visibility === "officers_only" ? "border-purple-200 bg-[#faf5fa]" : "border-border bg-white")}>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span className="font-medium text-fu-navy">{cm.author.full_name.replace(/\s*\(.*\)$/, "")}</span>
                <span>{ROLE_LABELS[cm.author_role]}</span>
                <span>· {formatDate(cm.created_at, true)}</span>
                {cm.visibility === "officers_only" && <span className="inline-flex items-center gap-1 font-medium text-fu-purple"><Lock className="size-3" /> Officers only</span>}
              </div>
              <p className="mt-1.5 whitespace-pre-wrap text-sm text-slate-800">{cm.body}</p>
            </div>
          ))}
        </div>
      )}
      <div className="mt-4 flex flex-col gap-2 border-t border-border pt-4">
        <label htmlFor="new-comment" className="text-sm font-medium">Add a comment</label>
        <Textarea id="new-comment" rows={3} value={body} onChange={(e) => setBody(e.target.value)} className="bg-white" />
        <div className="flex flex-wrap items-center justify-between gap-2">
          {user.role === "integrity_officer" ? (
            <NativeSelect className="w-auto" aria-label="Comment visibility" value={visibility}
              onChange={(e) => setVisibility(e.target.value as "shared" | "officers_only")}>
              <option value="officers_only">Officers only</option>
              <option value="shared">Shared with educator</option>
            </NativeSelect>
          ) : <span />}
          <Button onClick={add} disabled={busy || !body.trim()}>
            {busy ? <Loader2 className="size-4 animate-spin" /> : <MessageSquare className="size-4" />} Post comment
          </Button>
        </div>
      </div>
    </Panel>
  );
}

function HistoryTab({ caseId }: { caseId: number }) {
  const { data, error, loading, reload } = useApi(
    () => api<{ status_history: StatusHistory[]; activity: AuditEntry[] }>(`/api/cases/${caseId}/history`), [caseId]);
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading && !data) return <Loading />;
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Panel title="Status history">
        <ol className="relative ml-2 border-l border-border">
          {data?.status_history.map((h) => (
            <li key={h.id} className="mb-4 ml-5 last:mb-0">
              <span className="absolute -left-[5px] mt-1.5 size-2.5 rounded-full border-2 border-white bg-fu-royal" />
              <div className="flex flex-wrap items-center gap-2">
                {h.from_label && <><StatusBadge status={h.from_status!} label={h.from_label} /> <span className="text-xs text-muted-foreground">→</span></>}
                <StatusBadge status={h.to_status} label={h.to_label} />
              </div>
              <div className="mt-1 text-xs text-muted-foreground">{formatDate(h.created_at, true)} · {h.changed_by.full_name.replace(/\s*\(.*\)$/, "")}</div>
              {h.note && <p className="mt-1 text-sm text-slate-700">{h.note}</p>}
            </li>
          ))}
        </ol>
      </Panel>
      <Panel title="Activity (audit trail)" description="Every action on this case is recorded.">
        <ul className="flex flex-col divide-y divide-border">
          {data?.activity.map((a) => (
            <li key={a.id} className="py-2 text-sm">
              <span className="font-medium text-fu-navy">{a.actor?.full_name.replace(/\s*\(.*\)$/, "") ?? "System"}</span>{" "}
              <span className="text-slate-700">{actionLabel(a.action)}</span>
              {typeof a.details?.to === "string" && <span className="text-slate-500"> ({String(a.details.from)} → {String(a.details.to)})</span>}
              <div className="text-xs text-muted-foreground">{formatDate(a.created_at, true)}</div>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function AnalysisTab({ c, latest, onRun, running }: { c: CaseDetail; latest: Analysis | null; onRun: () => void; running: boolean }) {
  const { analysis } = useAnalysis(latest?.id ?? null);
  if (!latest) {
    return (
      <Panel>
        <EmptyState title="No AI analysis yet"
          description="The analysis compares the uploaded evidence, checks citations and references, and retrieves relevant University policy."
          action={c.permissions?.run_analysis ? <Button onClick={onRun} disabled={running}><Sparkles className="size-4" /> Run AI analysis</Button> : undefined} />
      </Panel>
    );
  }
  if (!analysis || analysis.status === "queued" || analysis.status === "running") return <Loading label="Analysis in progress…" />;
  if (analysis.status === "failed" || !analysis.report) return <Notice tone="warning">{analysis.error ?? "The analysis failed."}</Notice>;
  const r = analysis.report;
  return (
    <div className="flex flex-col gap-4">
      <Panel title="Latest analysis summary" description={`Analysis #${analysis.id} · ${formatDate(analysis.completed_at, true)}`}
        actions={<Button size="sm" render={<Link href={`/cases/${c.id}/analysis?id=${analysis.id}`} />}>Open full analysis</Button>}>
        <p className="text-sm text-slate-800">{r.case_overview}</p>
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          {r.category_assessments.map((ca) => (
            <div key={ca.category} className="flex items-center justify-between rounded-md border border-border px-3 py-2">
              <span className="text-sm font-medium text-fu-navy">{ca.label}</span>
              <StrengthBadge strength={ca.indicator_strength} />
            </div>
          ))}
        </div>
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div>
            <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Findings ({analysis.findings?.length ?? 0})</div>
            <ul className="space-y-1 text-sm text-slate-700">
              {analysis.findings?.slice(0, 6).map((f) => <li key={f.key}><span className="font-mono text-xs text-fu-navy">{f.key}</span> {f.title}</li>)}
            </ul>
          </div>
          <div>
            <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Missing information</div>
            {r.missing_information.length ? (
              <ul className="space-y-1 text-sm text-slate-700">{r.missing_information.map((m, i) => <li key={i}>• {m}</li>)}</ul>
            ) : <p className="text-sm text-muted-foreground">None identified.</p>}
          </div>
        </div>
      </Panel>
    </div>
  );
}

export default function CaseDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { user, meta } = useSession();
  const caseQ = useApi(() => api<CaseDetail>(`/api/cases/${id}`), [id]);
  const evQ = useApi(() => api<Evidence[]>(`/api/cases/${id}/evidence`), [id]);
  const anQ = useApi(() => api<Analysis[]>(`/api/cases/${id}/analyses`), [id]);
  const repQ = useApi(() => api<ReportFile[]>("/api/reports", { query: { case_id: id } }), [id]);
  const latestDone = anQ.data?.find((a) => a.status === "completed") ?? null;
  const latestAny = anQ.data?.[0] ?? null;
  const { analysis: latestFull } = useAnalysis(latestDone?.id ?? null);
  const officersQ = useApi(() => (user.role === "integrity_officer" ? api<UserRef[]>("/api/officers") : Promise.resolve([])), [user.role]);
  const commentsQ = useApi(() => api<Comment[]>(`/api/cases/${id}/comments`), [id]);
  const [statusOpen, setStatusOpen] = useState(false);
  const [decisionOpen, setDecisionOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  if (caseQ.loading && !caseQ.data) return <Loading />;
  if (caseQ.error || !caseQ.data) return <ErrorState message={caseQ.error ?? "Case not found."} onRetry={caseQ.reload} />;
  const c = caseQ.data;
  const p = c.permissions!;
  const refreshAll = () => { caseQ.reload(); anQ.reload(); repQ.reload(); commentsQ.reload(); };

  async function run(action: string, fn: () => Promise<void>) {
    setBusy(action);
    try { await fn(); } catch (err) { toast.error(errorMessage(err)); } finally { setBusy(null); }
  }
  const runAnalysis = () => run("analysis", async () => {
    const a = await api<Analysis>(`/api/cases/${c.id}/analyses`, { method: "POST" });
    toast.success("AI analysis started.");
    router.push(`/cases/${c.id}/analysis?id=${a.id}`);
  });
  const generateReport = () => run("report", async () => {
    const r = await api<ReportFile>(`/api/cases/${c.id}/reports`, { method: "POST" });
    toast.success("PDF report generated.");
    repQ.reload();
    window.location.assign(`/api/reports/${r.id}/download`);
  });
  const submit = () => run("submit", async () => {
    if (!window.confirm("Submit this concern for review by an Academic Integrity Officer? You will not be able to edit it afterwards unless more information is requested.")) return;
    await api(`/api/cases/${c.id}/submit`, { method: "POST" });
    toast.success("Case submitted for review.");
    refreshAll();
  });
  const remove = () => run("delete", async () => {
    if (!window.confirm(`Delete draft ${c.reference} and its evidence? This cannot be undone.`)) return;
    await api(`/api/cases/${c.id}`, { method: "DELETE" });
    toast.success("Draft deleted.");
    router.push("/cases");
  });
  const assign = (officerId: string) => run("assign", async () => {
    await api(`/api/cases/${c.id}/assign`, { body: { officer_id: officerId ? Number(officerId) : null } });
    toast.success("Assignment updated.");
    caseQ.reload();
  });

  const infoRequest = c.status === "additional_information_required"
    ? [...(commentsQ.data ?? [])].reverse().find((cm) => cm.body.startsWith("Additional information requested")) : undefined;

  return (
    <>
      <PageHeader
        eyebrow={<span className="flex items-center gap-2"><span className="font-mono">{c.reference}</span>{c.is_sample && <SampleBadge />}</span>}
        title={`${c.student.full_name}`}
        description={<>{c.student.student_number} · {c.assessment.unit_code}{c.assessment.unit_title ? ` – ${c.assessment.unit_title}` : ""} · {c.assessment.name}</>}
        actions={
          <>
            {p.edit && <Button variant="outline" render={<Link href={`/cases/${c.id}/edit`} />}><Pencil className="size-4" /> Edit</Button>}
            {p.delete && <Button variant="ghost" onClick={remove} disabled={!!busy}><Trash2 className="size-4 text-red-700" /> Delete draft</Button>}
            {p.run_analysis && (
              <Button variant="outline" onClick={runAnalysis} disabled={!!busy || !evQ.data?.length}>
                {busy === "analysis" ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />} Run AI analysis
              </Button>
            )}
            <Button variant="outline" onClick={generateReport} disabled={!!busy}>
              {busy === "report" ? <Loader2 className="size-4 animate-spin" /> : <FileDown className="size-4" />} Generate PDF report
            </Button>
            {p.submit && (
              <Button onClick={submit} disabled={!!busy}>
                <Send className="size-4" /> {c.status === "additional_information_required" ? "Resubmit for review" : "Submit for review"}
              </Button>
            )}
            {p.change_status && (
              <Button onClick={() => setStatusOpen(true)} disabled={!p.allowed_transitions.length}>Change status</Button>
            )}
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <StatusBadge status={c.status} label={c.status_label} />
        <StageBadge stage={c.stage} label={c.stage_label} />
        {c.category_labels.map((l) => <span key={l} className="rounded bg-secondary px-2 py-0.5 text-xs font-medium text-fu-navy">{l}</span>)}
      </div>

      <div className="mb-6"><StageTracker stage={c.stage} outcomeLabel={c.outcome_label} /></div>

      {infoRequest && (
        <div className="mb-5">
          <Notice tone="warning" icon={<AlertTriangle className="size-4" />} title="Additional information requested">
            <p className="whitespace-pre-wrap">{infoRequest.body.replace(/^Additional information requested:\s*/, "")}</p>
            <p className="mt-1 text-xs">Requested by {infoRequest.author.full_name.replace(/\s*\(.*\)$/, "")} · {relativeTime(infoRequest.created_at)}</p>
          </Notice>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Tabs defaultValue="overview" className="min-w-0">
          <TabsList className="h-auto flex-wrap justify-start">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="evidence">Evidence ({evQ.data?.length ?? 0})</TabsTrigger>
            <TabsTrigger value="analysis">AI analysis</TabsTrigger>
            <TabsTrigger value="policy">Policy references</TabsTrigger>
            <TabsTrigger value="comments">Comments ({commentsQ.data?.length ?? 0})</TabsTrigger>
            <TabsTrigger value="history">History</TabsTrigger>
            <TabsTrigger value="decision">Decision</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="mt-4 flex flex-col gap-5">
            <Panel title="Student and assessment">
              <KeyValue items={[
                ["Student", `${c.student.full_name} (${c.student.student_number})`],
                ["Email", c.student.email],
                ["Program", c.student.program],
                ["Unit", `${c.assessment.unit_code}${c.assessment.unit_title ? ` – ${c.assessment.unit_title}` : ""}`],
                ["Assessment", `${c.assessment.name} (${c.assessment.assessment_type})`],
                ["Submission date", formatDate(c.submission_date)],
                ["AI-use conditions", `${meta.ai_conditions[c.assessment.ai_use_condition] ?? c.assessment.ai_use_condition}${c.assessment.ai_use_details ? ` – ${c.assessment.ai_use_details}` : ""}`],
                ["Reported by", `${c.created_by.full_name}${c.submitted_at ? ` · submitted ${formatDate(c.submitted_at)}` : ""}`],
              ]} />
              {c.assessment.instructions && (
                <div className="mt-4 border-t border-border pt-4">
                  <div className="text-xs font-medium text-muted-foreground">Assessment instructions</div>
                  <p className="mt-1 whitespace-pre-wrap text-sm">{c.assessment.instructions}</p>
                </div>
              )}
            </Panel>
            <Panel title="Educator observations">
              <p className="whitespace-pre-wrap text-sm text-slate-800">{c.educator_observations || "None recorded."}</p>
              {c.other_category_description && <p className="mt-3 text-sm"><span className="font-medium">Other concern:</span> {c.other_category_description}</p>}
              {(c.student_ai_declaration || c.student_discussion_notes) && (
                <div className="mt-4 grid gap-4 border-t border-border pt-4 md:grid-cols-2">
                  <div>
                    <div className="text-xs font-medium text-muted-foreground">Student AI-use declaration</div>
                    <p className="mt-1 whitespace-pre-wrap text-sm">{c.student_ai_declaration || "—"}</p>
                  </div>
                  <div>
                    <div className="text-xs font-medium text-muted-foreground">Documented discussion with student</div>
                    <p className="mt-1 whitespace-pre-wrap text-sm">{c.student_discussion_notes || "—"}</p>
                  </div>
                </div>
              )}
            </Panel>
          </TabsContent>

          <TabsContent value="evidence" className="mt-4">
            <Panel title="Uploaded evidence" description="Files are served only to authorised users; every download is logged.">
              {evQ.data ? (
                <EvidenceUploader caseId={c.id} evidence={evQ.data} canModify={p.upload_evidence} onChange={evQ.reload} />
              ) : <Loading />}
            </Panel>
          </TabsContent>

          <TabsContent value="analysis" className="mt-4">
            {latestAny && latestAny.status !== "completed" && latestAny.status !== "failed" ? (
              <Notice tone="info">An analysis is in progress. <Link className="underline" href={`/cases/${c.id}/analysis?id=${latestAny.id}`}>View progress</Link></Notice>
            ) : (
              <AnalysisTab c={c} latest={latestDone} onRun={runAnalysis} running={busy === "analysis"} />
            )}
          </TabsContent>

          <TabsContent value="policy" className="mt-4">
            <Panel title="Relevant policy references" description="Sections retrieved by the most recent completed analysis.">
              {latestFull?.citations?.length ? (
                <div className="flex flex-col gap-3">{latestFull.citations.map((ct) => <PolicyCitationCard key={ct.key} c={ct} />)}</div>
              ) : <EmptyState title="No policy references yet" description="Run an AI analysis, or search the policy knowledge base." />}
            </Panel>
          </TabsContent>

          <TabsContent value="comments" className="mt-4"><CommentsTab c={c} /></TabsContent>
          <TabsContent value="history" className="mt-4"><HistoryTab caseId={c.id} /></TabsContent>

          <TabsContent value="decision" className="mt-4">
            <Panel title="Final authorised outcome"
              actions={p.record_decision && !["draft", "submitted"].includes(c.status) && (
                <Button size="sm" onClick={() => setDecisionOpen(true)}><Gavel className="size-4" /> {c.outcome ? "Amend outcome" : "Record outcome"}</Button>
              )}>
              {c.outcome ? (
                <KeyValue items={[
                  ["Outcome", <strong key="o" className="text-fu-navy">{c.outcome_label}</strong>],
                  ["Decided by", c.decided_by?.full_name],
                  ["Date", formatDate(c.decided_at, true)],
                  ["Rationale", <span key="r" className="whitespace-pre-wrap">{c.outcome_rationale}</span>],
                  ["Actions recorded", c.outcome_actions],
                ]} />
              ) : (
                <p className="text-sm text-muted-foreground">
                  No outcome has been recorded. Only an Academic Integrity Officer can record the outcome determined by the authorised
                  decision-maker{c.status === "submitted" ? ", after the case has been acknowledged for review" : ""}.
                </p>
              )}
            </Panel>
          </TabsContent>
        </Tabs>

        <aside className="flex flex-col gap-4">
          <Panel title="Case details" bodyClassName="p-4">
            <dl className="flex flex-col gap-3 text-sm">
              <div><dt className="text-xs text-muted-foreground">Assigned officer</dt>
                <dd className="mt-0.5">
                  {p.assign ? (
                    <NativeSelect aria-label="Assigned officer" value={c.assigned_officer?.id ?? ""} disabled={busy === "assign"}
                      onChange={(e) => assign(e.target.value)}>
                      <option value="">Unassigned</option>
                      {officersQ.data?.map((o) => <option key={o.id} value={o.id}>{o.full_name.replace(/\s*\(.*\)$/, "")}</option>)}
                    </NativeSelect>
                  ) : (c.assigned_officer?.full_name.replace(/\s*\(.*\)$/, "") ?? "Unassigned")}
                </dd>
              </div>
              <div><dt className="text-xs text-muted-foreground">Created</dt><dd>{formatDate(c.created_at, true)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Last updated</dt><dd>{formatDate(c.updated_at, true)}</dd></div>
              {c.closed_at && <div><dt className="text-xs text-muted-foreground">Closed</dt><dd>{formatDate(c.closed_at, true)}</dd></div>}
            </dl>
          </Panel>
          {p.change_status && (
            <Panel title="Officer actions" bodyClassName="p-4">
              <div className="flex flex-col gap-2">
                <Button variant="outline" onClick={() => setStatusOpen(true)} disabled={!p.allowed_transitions.length}>Change status</Button>
                {p.record_decision && !["draft", "submitted"].includes(c.status) && (
                  <Button variant="outline" onClick={() => setDecisionOpen(true)}><Gavel className="size-4" /> {c.outcome ? "Amend outcome" : "Record outcome"}</Button>
                )}
                {c.status === "submitted" && <p className="text-xs text-muted-foreground">Move the case to &quot;Awaiting Review&quot; or &quot;Under Investigation&quot; before recording an outcome.</p>}
              </div>
            </Panel>
          )}
          <Panel title="Reports" bodyClassName="p-4">
            {repQ.data?.length ? (
              <ul className="flex flex-col gap-2 text-sm">
                {repQ.data.slice(0, 5).map((r) => (
                  <li key={r.id} className="flex items-center justify-between gap-2">
                    <span className="text-xs text-slate-600">{formatDate(r.created_at, true)}</span>
                    <a className="text-xs font-medium text-fu-royal hover:underline" href={`/api/reports/${r.id}/download`}>Download PDF</a>
                  </li>
                ))}
              </ul>
            ) : <p className="text-xs text-muted-foreground">No reports generated yet.</p>}
          </Panel>
          <p className="px-1 text-xs leading-relaxed text-muted-foreground">
            Automated analysis is decision support only. It cannot establish that misconduct occurred. Human review and procedural
            fairness are required at every stage.
          </p>
        </aside>
      </div>

      <StatusChangeDialog c={c} open={statusOpen} onOpenChange={setStatusOpen} onDone={refreshAll} />
      {decisionOpen && <DecisionDialog c={c} open={decisionOpen} onOpenChange={setDecisionOpen} onDone={refreshAll} />}
    </>
  );
}
