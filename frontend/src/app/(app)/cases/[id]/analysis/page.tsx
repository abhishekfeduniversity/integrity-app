"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, FileDown, Loader2, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { AnalysisView, useAnalysis } from "@/components/analysis-view";
import { StatusBadge } from "@/components/badges";
import { EmptyState, ErrorState, Loading, NativeSelect, PageHeader } from "@/components/page";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Analysis, CaseDetail, ReportFile } from "@/lib/types";
import { useApi } from "@/lib/use-api";

function AnalysisPageInner() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const [busy, setBusy] = useState<"run" | "report" | null>(null);
  const caseQ = useApi(() => api<CaseDetail>(`/api/cases/${id}`), [id]);
  const listQ = useApi(() => api<Analysis[]>(`/api/cases/${id}/analyses`), [id]);
  const selected = Number(params.get("id")) || listQ.data?.[0]?.id || null;
  const { analysis, error } = useAnalysis(selected);

  async function rerun() {
    setBusy("run");
    try {
      const a = await api<Analysis>(`/api/cases/${id}/analyses`, { method: "POST" });
      await listQ.reload();
      router.replace(`/cases/${id}/analysis?id=${a.id}`);
      toast.success("New analysis started.");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function report() {
    setBusy("report");
    try {
      const r = await api<ReportFile>(`/api/cases/${id}/reports`, { method: "POST" });
      toast.success("PDF report generated.");
      window.location.assign(`/api/reports/${r.id}/download`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  if (caseQ.loading && !caseQ.data) return <Loading />;
  if (caseQ.error || !caseQ.data) return <ErrorState message={caseQ.error ?? "Case not found."} onRetry={caseQ.reload} />;
  const c = caseQ.data;

  return (
    <>
      <PageHeader
        eyebrow={<span className="font-mono">{c.reference}</span>}
        title="AI analysis results"
        description={<>{c.student.full_name} ({c.student.student_number}) · {c.assessment.unit_code} · {c.assessment.name}</>}
        actions={
          <>
            <StatusBadge status={c.status} label={c.status_label} />
            <Button variant="outline" render={<Link href={`/cases/${id}`} />}><ArrowLeft className="size-4" /> Case</Button>
            {c.permissions?.run_analysis && (
              <Button variant="outline" onClick={rerun} disabled={busy !== null || analysis?.status === "running" || analysis?.status === "queued"}>
                {busy === "run" ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} Run again
              </Button>
            )}
            <Button onClick={report} disabled={busy !== null || analysis?.status !== "completed"}>
              {busy === "report" ? <Loader2 className="size-4 animate-spin" /> : <FileDown className="size-4" />} Generate PDF report
            </Button>
          </>
        }
      />
      {listQ.data && listQ.data.length > 1 && (
        <div className="mb-4 flex items-center gap-2 text-sm">
          <label htmlFor="analysis-select" className="text-muted-foreground">Analysis run:</label>
          <NativeSelect id="analysis-select" className="w-auto" value={selected ?? ""}
            onChange={(e) => router.replace(`/cases/${id}/analysis?id=${e.target.value}`)}>
            {listQ.data.map((a) => (
              <option key={a.id} value={a.id}>#{a.id} · {formatDate(a.created_at, true)} · {a.status} · {a.finding_count} findings</option>
            ))}
          </NativeSelect>
        </div>
      )}
      {error ? <ErrorState message={error} />
        : !selected && !listQ.loading ? (
          <EmptyState title="No analysis has been run for this case"
            action={c.permissions?.run_analysis ? <Button onClick={rerun}>Run AI analysis</Button> : undefined} />
        ) : !analysis ? <Loading label="Loading analysis…" /> : <AnalysisView analysis={analysis} />}
    </>
  );
}

export default function AnalysisPage() {
  return <Suspense fallback={<Loading />}><AnalysisPageInner /></Suspense>;
}
