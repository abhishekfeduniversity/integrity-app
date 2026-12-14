"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  FileImage,
  FileText,
  Loader2,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { KeyValue, NativeSelect } from "@/components/page";
import { api, errorMessage, uploadWithProgress } from "@/lib/api";
import { formatBytes, formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Evidence } from "@/lib/types";
import { cn } from "@/lib/utils";

const ACCEPT = ".pdf,.docx,.txt,.png,.jpg,.jpeg,.gif,.webp";
const ALLOWED = /\.(pdf|docx|txt|png|jpe?g|gif|webp)$/i;

interface PendingUpload {
  id: string;
  file: File;
  role: string;
  description: string;
  progress: number;
  state: "ready" | "uploading" | "error";
  error?: string;
  abort?: () => void;
}

const STATUS_UI: Record<Evidence["processing_status"], { label: string; className: string; icon: typeof CheckCircle2 }> = {
  extracted: { label: "Text extracted", className: "text-emerald-700", icon: CheckCircle2 },
  no_text: { label: "No text extracted", className: "text-amber-700", icon: AlertTriangle },
  failed: { label: "Extraction failed", className: "text-red-700", icon: AlertTriangle },
  pending: { label: "Pending", className: "text-blue-700", icon: Loader2 },
  processing: { label: "Processing", className: "text-blue-700", icon: Loader2 },
};

export function EvidenceStatus({ ev }: { ev: Evidence }) {
  const ui = STATUS_UI[ev.processing_status];
  const Icon = ui.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 text-xs font-medium", ui.className)} title={ev.processing_error ?? undefined}>
      <Icon className={cn("size-3.5", ev.processing_status === "processing" && "animate-spin")} /> {ui.label}
    </span>
  );
}

export function EvidencePreviewDialog({ evidenceId, onClose }: { evidenceId: number | null; onClose: () => void }) {
  const [data, setData] = useState<Evidence | null>(null);
  useEffect(() => {
    if (evidenceId === null) return;
    let cancelled = false;
    api<Evidence>(`/api/evidence/${evidenceId}`)
      .then((d) => { if (!cancelled) setData(d); })
      .catch((e) => toast.error(errorMessage(e)));
    return () => { cancelled = true; setData(null); };
  }, [evidenceId]);
  const { meta } = useSession();
  return (
    <Dialog open={evidenceId !== null} onOpenChange={(o) => { if (!o) onClose(); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{data?.original_filename ?? "Evidence"}</DialogTitle>
          <DialogDescription>
            {data ? meta.evidence_roles[data.evidence_role] : "Loading…"}
          </DialogDescription>
        </DialogHeader>
        {!data ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Loading…</div>
        ) : (
          <div className="flex flex-col gap-4">
            <KeyValue items={[
              ["Type / size", `${data.file_type.toUpperCase()} · ${formatBytes(data.size_bytes)}`],
              ["Processing", <EvidenceStatus key="s" ev={data} />],
              ["Words / pages", `${data.word_count ?? 0} words${data.page_count ? ` · ${data.page_count} pages` : ""}`],
              ["Uploaded", `${formatDate(data.created_at, true)} by ${data.uploaded_by.full_name}`],
              ["SHA-256", <code key="h" className="break-all font-mono text-[11px]">{data.sha256}</code>],
              ["Description", data.description],
              ...Object.entries(data.metadata ?? {}).map(([k, v]) => [`Metadata: ${k.replace(/_/g, " ")}`, String(v)] as [string, string]),
            ]} />
            {data.file_type === "image" && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`/api/evidence/${data.id}/download?inline=true`} alt={data.original_filename}
                className="max-h-[50vh] rounded border border-border object-contain" />
            )}
            {data.text ? (
              <div>
                <div className="mb-1.5 text-xs font-medium text-muted-foreground">Extracted text</div>
                <pre className="max-h-[45vh] overflow-auto whitespace-pre-wrap rounded-md border border-border bg-muted/40 p-3 font-sans text-[13px] leading-relaxed">
                  {data.text}
                </pre>
              </div>
            ) : data.processing_error && <p className="text-sm text-amber-800">{data.processing_error}</p>}
            <div className="flex gap-2">
              <Button variant="outline" render={<a href={`/api/evidence/${data.id}/download`} />}>
                <Download className="size-4" /> Download original
              </Button>
              {(data.file_type === "pdf" || data.file_type === "image") && (
                <Button variant="ghost" render={<a href={`/api/evidence/${data.id}/download?inline=true`} target="_blank" rel="noopener noreferrer" />}>
                  <Eye className="size-4" /> Open in new tab
                </Button>
              )}
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function EvidenceUploader({
  caseId,
  evidence,
  onChange,
  canModify,
}: {
  caseId: number;
  evidence: Evidence[];
  onChange: () => void;
  canModify: boolean;
}) {
  const { meta, user } = useSession();
  const inputRef = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState<PendingUpload[]>([]);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState<number | null>(null);
  const maxBytes = meta.max_upload_mb * 1024 * 1024;
  const defaultRole = evidence.some((e) => e.evidence_role === "student_submission") ? "comparison_source" : "student_submission";

  function addFiles(files: FileList | File[]) {
    const items: PendingUpload[] = [];
    for (const file of Array.from(files)) {
      let error: string | undefined;
      if (!ALLOWED.test(file.name)) error = "Unsupported file type.";
      else if (file.size > maxBytes) error = `Larger than ${meta.max_upload_mb} MB.`;
      else if (file.size === 0) error = "File is empty.";
      items.push({
        id: `${file.name}-${file.size}-${Math.random().toString(36).slice(2)}`,
        file,
        role: /similarity|turnitin/i.test(file.name) ? "similarity_report"
          : /instruction|brief|rubric/i.test(file.name) ? "assessment_instructions"
          : /declar/i.test(file.name) ? "ai_declaration" : defaultRole,
        description: "",
        progress: 0,
        state: error ? "error" : "ready",
        error,
      });
    }
    setPending((p) => [...p, ...items]);
  }

  async function upload(item: PendingUpload) {
    const form = new FormData();
    form.append("file", item.file);
    form.append("evidence_role", item.role);
    if (item.description.trim()) form.append("description", item.description.trim());
    const { promise, abort } = uploadWithProgress<Evidence>(`/api/cases/${caseId}/evidence`, form, (f) =>
      setPending((p) => p.map((x) => (x.id === item.id ? { ...x, progress: f } : x))));
    setPending((p) => p.map((x) => (x.id === item.id ? { ...x, state: "uploading", abort } : x)));
    try {
      const ev = await promise;
      setPending((p) => p.filter((x) => x.id !== item.id));
      if (ev.warning) toast.warning(ev.warning);
      if (ev.processing_status === "extracted") toast.success(`${ev.original_filename}: ${ev.word_count} words extracted.`);
      else toast.warning(`${ev.original_filename}: ${ev.processing_error ?? "no text extracted"}`);
      onChange();
    } catch (err) {
      setPending((p) => p.map((x) => (x.id === item.id ? { ...x, state: "error", error: errorMessage(err) } : x)));
    }
  }

  async function uploadAll() {
    await Promise.all(pending.filter((p) => p.state === "ready").map(upload));
  }

  async function remove(ev: Evidence) {
    if (!window.confirm(`Remove "${ev.original_filename}" from this case? This is recorded in the audit trail.`)) return;
    try {
      await api(`/api/evidence/${ev.id}`, { method: "DELETE" });
      toast.success("Evidence removed.");
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function changeRole(ev: Evidence, role: string) {
    try {
      await api(`/api/evidence/${ev.id}`, { method: "PATCH", body: { evidence_role: role } });
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <div className="flex flex-col gap-4">
      {canModify && (
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
          className={cn("flex flex-col items-center justify-center gap-2 rounded-md border-2 border-dashed px-6 py-8 text-center transition-colors",
            dragging ? "border-fu-royal bg-blue-50" : "border-slate-300 bg-slate-50/60")}
        >
          <UploadCloud className="size-8 text-fu-blue" />
          <div className="text-sm font-medium text-fu-navy">Drag and drop files here, or</div>
          <Button type="button" variant="outline" onClick={() => inputRef.current?.click()}>Choose files</Button>
          <p className="text-xs text-muted-foreground">
            PDF, DOCX, TXT or images (PNG, JPG, GIF, WEBP) · up to {meta.max_upload_mb} MB each. Files are validated by
            content, stored securely and their text is extracted for analysis.
          </p>
          <input ref={inputRef} type="file" multiple accept={ACCEPT} className="hidden"
            onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
        </div>
      )}

      {pending.length > 0 && (
        <div className="rounded-md border border-border">
          <div className="flex items-center justify-between border-b border-border bg-muted/50 px-4 py-2">
            <span className="text-sm font-medium text-fu-navy">Ready to upload ({pending.length})</span>
            <Button size="sm" onClick={uploadAll} disabled={!pending.some((p) => p.state === "ready")}>
              <UploadCloud className="size-4" /> Upload all
            </Button>
          </div>
          <ul>
            {pending.map((p) => (
              <li key={p.id} className="grid gap-2 border-b border-border px-4 py-3 last:border-0 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)_auto] md:items-center">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium">{p.file.name}</div>
                  <div className="text-xs text-muted-foreground">{formatBytes(p.file.size)}</div>
                  {p.state === "uploading" && (
                    <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-200" role="progressbar"
                      aria-valuenow={Math.round(p.progress * 100)} aria-valuemin={0} aria-valuemax={100}>
                      <div className="h-full bg-fu-royal transition-all" style={{ width: `${Math.round(p.progress * 100)}%` }} />
                    </div>
                  )}
                  {p.error && <div className="mt-1 text-xs font-medium text-red-700">{p.error}</div>}
                </div>
                <NativeSelect aria-label="Type of evidence" value={p.role} disabled={p.state === "uploading"}
                  onChange={(e) => setPending((all) => all.map((x) => (x.id === p.id ? { ...x, role: e.target.value } : x)))}>
                  {Object.entries(meta.evidence_roles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </NativeSelect>
                <Input placeholder="Description (optional)" value={p.description} disabled={p.state === "uploading"} className="h-9 bg-white"
                  onChange={(e) => setPending((all) => all.map((x) => (x.id === p.id ? { ...x, description: e.target.value } : x)))} />
                <div className="flex items-center justify-end gap-1">
                  {p.state === "ready" && <Button size="sm" variant="secondary" onClick={() => upload(p)}>Upload</Button>}
                  {p.state === "uploading" ? (
                    <Button size="sm" variant="ghost" onClick={() => p.abort?.()}>Cancel</Button>
                  ) : (
                    <Button size="icon-sm" variant="ghost" aria-label="Remove from list"
                      onClick={() => setPending((all) => all.filter((x) => x.id !== p.id))}><X className="size-4" /></Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      {evidence.length === 0 ? (
        <p className="rounded-md border border-border bg-white px-4 py-6 text-center text-sm text-muted-foreground">
          No evidence uploaded yet.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-2 font-medium">File</th>
                <th className="px-3 py-2 font-medium">Type of evidence</th>
                <th className="px-3 py-2 font-medium">Processing</th>
                <th className="px-3 py-2 font-medium">Uploaded</th>
                <th className="px-4 py-2 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {evidence.map((ev) => {
                const Icon = ev.file_type === "image" ? FileImage : FileText;
                const mayEdit = canModify && (user.role === "educator" || ev.uploaded_by.id === user.id);
                return (
                  <tr key={ev.id} className="border-t border-border">
                    <td className="px-4 py-2.5">
                      <div className="flex items-start gap-2">
                        <Icon className="mt-0.5 size-4 shrink-0 text-fu-blue" />
                        <div className="min-w-0">
                          <div className="truncate font-medium">{ev.original_filename}</div>
                          <div className="text-xs text-muted-foreground">
                            {ev.file_type.toUpperCase()} · {formatBytes(ev.size_bytes)}
                            {ev.word_count ? ` · ${ev.word_count} words` : ""}
                            {ev.description ? ` · ${ev.description}` : ""}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      {mayEdit ? (
                        <NativeSelect aria-label="Type of evidence" value={ev.evidence_role} className="h-8 text-xs"
                          onChange={(e) => changeRole(ev, e.target.value)}>
                          {Object.entries(meta.evidence_roles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                        </NativeSelect>
                      ) : <span className="text-slate-700">{meta.evidence_roles[ev.evidence_role]}</span>}
                    </td>
                    <td className="px-3 py-2.5"><EvidenceStatus ev={ev} /></td>
                    <td className="px-3 py-2.5 text-xs text-muted-foreground">
                      {formatDate(ev.created_at, true)}<br />{ev.uploaded_by.full_name.replace(/\s*\(.*\)$/, "")}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="ghost" onClick={() => setPreview(ev.id)}><Eye className="size-4" /> Preview</Button>
                        <Button size="icon-sm" variant="ghost" aria-label="Download" render={<a href={`/api/evidence/${ev.id}/download`} />}>
                          <Download className="size-4" />
                        </Button>
                        {mayEdit && (
                          <Button size="icon-sm" variant="ghost" aria-label={`Remove ${ev.original_filename}`} onClick={() => remove(ev)}>
                            <Trash2 className="size-4 text-red-700" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <EvidencePreviewDialog evidenceId={preview} onClose={() => setPreview(null)} />
    </div>
  );
}
