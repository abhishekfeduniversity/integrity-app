"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FlaskConical,
  Loader2,
  Pencil,
  Save,
  Send,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EvidenceUploader } from "@/components/evidence-uploader";
import { Field, KeyValue, NativeSelect, Notice, PageHeader, Panel } from "@/components/page";
import { api, errorMessage } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Analysis, CaseDetail, CaseInput, Evidence } from "@/lib/types";
import { cn } from "@/lib/utils";

const STEPS = ["Student & assessment", "Describe the concern", "Supporting evidence", "Review & submit"];

const EMPTY: CaseInput = {
  student_number: "", student_name: "", student_email: null, program: null, unit_code: "", unit_title: null,
  assessment_name: "", assessment_type: "Essay", submission_date: null, assessment_instructions: null,
  ai_use_condition: "not_specified", ai_use_details: null, categories: [], other_category_description: null,
  educator_observations: null, student_ai_declaration: null, student_discussion_notes: null,
};

const CATEGORY_HELP: Record<string, string> = {
  plagiarism: "Work of others presented without proper acknowledgement.",
  unauthorised_ai: "AI used beyond what the assessment permits, or without acknowledgement.",
  contract_cheating: "Another person or service may have produced the work.",
  collusion: "Unauthorised collaboration with other students.",
  fabrication: "Invented or falsified data, sources or citations.",
  exam_cheating: "Unauthorised material or communication in an exam/test.",
  duplicate_submission: "Previously assessed work resubmitted without permission.",
  impersonation: "Someone else completed the assessment or attended.",
  academic_fraud: "False representation to gain an unfair advantage.",
  paraphrasing_software: "Text-spinners or paraphrasing tools used to disguise copied work.",
  other: "Another type of potential breach (describe below).",
};

export function fromDetail(c: CaseDetail): CaseInput {
  return {
    student_number: c.student.student_number, student_name: c.student.full_name, student_email: c.student.email,
    program: c.student.program, unit_code: c.assessment.unit_code, unit_title: c.assessment.unit_title,
    assessment_name: c.assessment.name, assessment_type: c.assessment.assessment_type, submission_date: c.submission_date,
    assessment_instructions: c.assessment.instructions, ai_use_condition: c.assessment.ai_use_condition,
    ai_use_details: c.assessment.ai_use_details, categories: c.categories,
    other_category_description: c.other_category_description, educator_observations: c.educator_observations,
    student_ai_declaration: c.student_ai_declaration, student_discussion_notes: c.student_discussion_notes,
  };
}

type Errors = Partial<Record<keyof CaseInput, string>>;

function validate(step: number, v: CaseInput): Errors {
  const e: Errors = {};
  if (step === 0) {
    if (!/^[A-Za-z0-9-]{3,32}$/.test(v.student_number)) e.student_number = "Enter a valid student ID (letters, digits, hyphen).";
    if (v.student_name.trim().length < 2) e.student_name = "Enter the student's name.";
    if (v.student_email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.student_email)) e.student_email = "Enter a valid email address.";
    if (!/^[A-Za-z0-9]{3,20}$/.test(v.unit_code)) e.unit_code = "Enter a unit code such as ITECH1100.";
    if (v.assessment_name.trim().length < 2) e.assessment_name = "Enter the assessment name.";
    if (v.submission_date && v.submission_date > new Date().toISOString().slice(0, 10)) e.submission_date = "Submission date cannot be in the future.";
  }
  if (step === 1) {
    if (!v.categories.length) e.categories = "Select at least one category.";
    if (v.categories.includes("other") && !v.other_category_description?.trim()) e.other_category_description = "Describe the other concern.";
    if (!v.educator_observations?.trim() || v.educator_observations.trim().length < 20)
      e.educator_observations = "Describe what you observed (at least 20 characters).";
  }
  return e;
}

function clean(v: CaseInput): CaseInput {
  const out = { ...v } as Record<string, unknown>;
  Object.keys(out).forEach((k) => { if (typeof out[k] === "string" && (out[k] as string).trim() === "") out[k] = null; });
  ["student_number", "student_name", "unit_code", "assessment_name", "assessment_type", "ai_use_condition"].forEach((k) => {
    out[k] = ((v as unknown as Record<string, string>)[k] ?? "").trim();
  });
  return out as unknown as CaseInput;
}

export function CaseWizard({ existing }: { existing?: CaseDetail }) {
  const router = useRouter();
  const { meta } = useSession();
  const [step, setStep] = useState(0);
  const [values, setValues] = useState<CaseInput>(existing ? fromDetail(existing) : EMPTY);
  const [errors, setErrors] = useState<Errors>({});
  const [caseId, setCaseId] = useState<number | null>(existing?.id ?? null);
  const [reference, setReference] = useState<string | null>(existing?.reference ?? null);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [confirmSubmit, setConfirmSubmit] = useState(false);

  const isInfoRequest = existing?.status === "additional_information_required";

  useEffect(() => {
    if (caseId) api<Evidence[]>(`/api/cases/${caseId}/evidence`).then(setEvidence).catch(() => undefined);
  }, [caseId]);

  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  function set<K extends keyof CaseInput>(key: K, value: CaseInput[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
    setDirty(true);
  }

  function fillDemo() {
    const n = Math.floor(10000 + Math.random() * 89999);
    setValues((v) => ({
      ...v, student_number: `3098${n}`, student_name: "Jordan Example (synthetic)",
      student_email: `jordan.example${n}@students.example.edu.au`, program: "Bachelor of Information Technology (synthetic)",
      unit_code: "ITECH1100", unit_title: "Understanding the Digital Revolution (sample)", assessment_name: "Assignment 1 – Research report",
      assessment_type: "Report", submission_date: new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10),
      assessment_instructions: "Write a 1,500 word research report on a digital technology of your choice, citing at least five scholarly sources in APA 7th style.",
      ai_use_condition: "limited_with_acknowledgement",
      ai_use_details: "Generative AI may be used for brainstorming only and must be acknowledged in an appendix.",
    }));
    setDirty(true);
  }

  async function saveDraft(): Promise<number | null> {
    setSaving(true);
    try {
      const body = clean(values);
      const saved = caseId
        ? await api<CaseDetail>(`/api/cases/${caseId}`, { method: "PATCH", body })
        : await api<CaseDetail>("/api/cases", { body });
      setCaseId(saved.id);
      setReference(saved.reference);
      setDirty(false);
      if (!caseId) {
        toast.success(`Draft ${saved.reference} created.`);
        window.history.replaceState(null, "", `/cases/${saved.id}/edit`);
      }
      return saved.id;
    } catch (err) {
      toast.error(errorMessage(err));
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function goTo(target: number) {
    if (target > step) {
      for (let s = step; s < Math.min(target, 2); s++) {
        const e = validate(s, values);
        if (Object.keys(e).length) {
          setErrors(e);
          setStep(s);
          toast.error("Please correct the highlighted fields.");
          return;
        }
      }
      if (target >= 2 && (dirty || !caseId)) {
        const id = await saveDraft();
        if (!id) return;
      }
    }
    setStep(target);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function startAnalysis() {
    const id = caseId ?? (await saveDraft());
    if (!id) return;
    if (dirty && !(await saveDraft())) return;
    try {
      const a = await api<Analysis>(`/api/cases/${id}/analyses`, { method: "POST" });
      toast.success("AI analysis started.");
      router.push(`/cases/${id}/analysis?id=${a.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  async function submit() {
    if (!caseId) return;
    if (dirty && !(await saveDraft())) return;
    setSaving(true);
    try {
      await api(`/api/cases/${caseId}/submit`, { method: "POST" });
      toast.success("Case submitted for review by an Academic Integrity Officer.");
      router.push(`/cases/${caseId}`);
    } catch (err) {
      toast.error(errorMessage(err));
      setSaving(false);
      setConfirmSubmit(false);
    }
  }

  const textInput = (key: keyof CaseInput, props: React.ComponentProps<typeof Input> = {}) => (
    <Input id={key} value={(values[key] as string | null) ?? ""} aria-invalid={!!errors[key]}
      onChange={(e) => set(key, e.target.value as never)} className="h-9 bg-white" {...props} />
  );

  return (
    <>
      <PageHeader
        eyebrow={reference ? <span className="font-mono">{reference}</span> : "New case"}
        title={existing ? (isInfoRequest ? "Provide additional information" : "Edit integrity case") : "Create new integrity case"}
        description="Record a potential academic integrity concern. Saving a draft does not report the student; the concern is only sent for review when you submit it."
        actions={
          <Button variant="outline" render={<Link href={caseId ? `/cases/${caseId}` : "/cases"} />}>
            <ArrowLeft className="size-4" /> {caseId ? "Back to case" : "Cancel"}
          </Button>
        }
      />

      <ol className="mb-6 grid grid-cols-2 gap-2 md:grid-cols-4" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li key={label}>
            <button type="button" onClick={() => goTo(i)} aria-current={step === i ? "step" : undefined}
              className={cn("flex w-full items-center gap-2.5 rounded-md border px-3 py-2.5 text-left text-sm transition-colors",
                step === i ? "border-fu-navy bg-white shadow-[inset_0_-2px_0_var(--fu-royal)]"
                  : i < step ? "border-border bg-white hover:bg-accent" : "border-border bg-muted/50 text-muted-foreground hover:bg-white")}>
              <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold",
                i < step ? "bg-fu-mint-dark text-white" : step === i ? "bg-fu-navy text-white" : "bg-slate-200 text-slate-600")}>
                {i < step ? <Check className="size-3.5" /> : i + 1}
              </span>
              <span className={cn("font-medium", step === i && "text-fu-navy")}>{label}</span>
            </button>
          </li>
        ))}
      </ol>

      {isInfoRequest && step < 3 && (
        <div className="mb-4">
          <Notice tone="warning" title="An Academic Integrity Officer has requested additional information">
            Review the officer&apos;s request on the case page, update the details or add evidence, then resubmit from the Review step.
          </Notice>
        </div>
      )}

      {step === 0 && (
        <Panel title="Student and assessment information"
          description="Use only the information needed to identify the student and assessment."
          actions={meta.demo_mode && !existing && (
            <Button type="button" size="sm" variant="outline" onClick={fillDemo}>
              <FlaskConical className="size-4" /> Fill with synthetic demo data
            </Button>
          )}>
          <div className="grid gap-5 md:grid-cols-2">
            <Field label="Student ID" htmlFor="student_number" required error={errors.student_number}
              hint={meta.demo_mode ? "Demo mode: use dummy identifiers only." : undefined}>
              {textInput("student_number", { inputMode: "text", autoComplete: "off" })}
            </Field>
            <Field label="Student name" htmlFor="student_name" required error={errors.student_name}>{textInput("student_name")}</Field>
            <Field label="Student email" htmlFor="student_email" error={errors.student_email}>{textInput("student_email", { type: "email" })}</Field>
            <Field label="Course / program" htmlFor="program">{textInput("program", { placeholder: "e.g. Bachelor of Business" })}</Field>
            <Field label="Unit / course code" htmlFor="unit_code" required error={errors.unit_code}>
              {textInput("unit_code", { placeholder: "e.g. ITECH1100", className: "h-9 bg-white uppercase" })}
            </Field>
            <Field label="Unit title" htmlFor="unit_title">{textInput("unit_title")}</Field>
            <Field label="Assessment name" htmlFor="assessment_name" required error={errors.assessment_name}>{textInput("assessment_name")}</Field>
            <Field label="Assessment type" htmlFor="assessment_type" required>
              <NativeSelect id="assessment_type" value={values.assessment_type} onChange={(e) => set("assessment_type", e.target.value)}>
                {meta.assessment_types.map((t) => <option key={t}>{t}</option>)}
              </NativeSelect>
            </Field>
            <Field label="Submission date" htmlFor="submission_date" error={errors.submission_date}>
              {textInput("submission_date", { type: "date", max: new Date().toISOString().slice(0, 10) })}
            </Field>
            <Field label="Permitted AI-use conditions" htmlFor="ai_use_condition" required
              hint="As communicated to students for this assessment.">
              <NativeSelect id="ai_use_condition" value={values.ai_use_condition} onChange={(e) => set("ai_use_condition", e.target.value)}>
                {Object.entries(meta.ai_conditions).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </NativeSelect>
            </Field>
            <Field label="AI-use conditions (details)" htmlFor="ai_use_details" className="md:col-span-2"
              hint="Quote the wording given to students (e.g. from the unit description or Moodle).">
              <Textarea id="ai_use_details" rows={2} value={values.ai_use_details ?? ""} onChange={(e) => set("ai_use_details", e.target.value)} className="bg-white" />
            </Field>
            <Field label="Assessment instructions" htmlFor="assessment_instructions" className="md:col-span-2"
              hint="Paste the task instructions, or upload them as evidence in step 3.">
              <Textarea id="assessment_instructions" rows={4} value={values.assessment_instructions ?? ""} onChange={(e) => set("assessment_instructions", e.target.value)} className="bg-white" />
            </Field>
          </div>
        </Panel>
      )}

      {step === 1 && (
        <div className="flex flex-col gap-6">
          <Panel title="Type of concern" description="Select every category that may apply. Classification can change during review.">
            {errors.categories && <p className="mb-3 text-sm font-medium text-red-700">{errors.categories}</p>}
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {Object.entries(meta.categories).map(([k, label]) => {
                const checked = values.categories.includes(k);
                return (
                  <label key={k} className={cn("flex cursor-pointer gap-3 rounded-md border px-3 py-2.5 transition-colors",
                    checked ? "border-fu-navy bg-accent" : "border-border bg-white hover:bg-slate-50")}>
                    <input type="checkbox" className="mt-0.5 size-4 accent-[var(--fu-navy)]" checked={checked}
                      onChange={(e) => set("categories", e.target.checked ? [...values.categories, k] : values.categories.filter((c) => c !== k))} />
                    <span>
                      <span className="block text-sm font-medium text-fu-navy">{label}</span>
                      <span className="block text-xs text-muted-foreground">{CATEGORY_HELP[k]}</span>
                    </span>
                  </label>
                );
              })}
            </div>
            {values.categories.includes("other") && (
              <Field label="Describe the other concern" htmlFor="other_category_description" required className="mt-4"
                error={errors.other_category_description}>
                {textInput("other_category_description")}
              </Field>
            )}
          </Panel>
          <Panel title="Your observations">
            <div className="flex flex-col gap-5">
              <Field label="What did you observe?" htmlFor="educator_observations" required error={errors.educator_observations}
                hint="Describe specific, factual observations (what, where in the work, how you noticed it). Avoid conclusions about intent.">
                <Textarea id="educator_observations" rows={6} value={values.educator_observations ?? ""}
                  onChange={(e) => set("educator_observations", e.target.value)} className="bg-white" aria-invalid={!!errors.educator_observations} />
              </Field>
              <Field label="Student's AI-use declaration (if any)" htmlFor="student_ai_declaration"
                hint="Paste the student's acknowledgement of AI use exactly as submitted, or upload it as evidence.">
                <Textarea id="student_ai_declaration" rows={3} value={values.student_ai_declaration ?? ""}
                  onChange={(e) => set("student_ai_declaration", e.target.value)} className="bg-white" />
              </Field>
              <Field label="Documented discussion with the student (if held)" htmlFor="student_discussion_notes"
                hint="Record what was discussed and the student's explanations. Only include discussions held through an appropriate, documented process.">
                <Textarea id="student_discussion_notes" rows={3} value={values.student_discussion_notes ?? ""}
                  onChange={(e) => set("student_discussion_notes", e.target.value)} className="bg-white" />
              </Field>
            </div>
          </Panel>
        </div>
      )}

      {step === 2 && caseId && (
        <Panel title="Supporting evidence"
          description="Tag each file with its type so the analysis compares the right documents (e.g. the student's submission against a suspected source).">
          <div className="mb-4">
            <Notice tone="info">
              Upload the <strong>student submission</strong> plus any <strong>comparison sources</strong>, <strong>other students&apos; submissions</strong>
              {" "}(for collusion), the student&apos;s <strong>prior work</strong>, similarity reports, assessment instructions and AI declarations.
              Images are stored for visual review; automatic text recognition (OCR) is not configured.
            </Notice>
          </div>
          <EvidenceUploader caseId={caseId} evidence={evidence} canModify
            onChange={() => api<Evidence[]>(`/api/cases/${caseId}/evidence`).then(setEvidence)} />
        </Panel>
      )}

      {step === 3 && (
        <div className="flex flex-col gap-6">
          <Panel title="Student and assessment" actions={<Button size="sm" variant="ghost" onClick={() => goTo(0)}><Pencil className="size-3.5" /> Edit</Button>}>
            <KeyValue items={[
              ["Student", `${values.student_name} (${values.student_number})`],
              ["Email", values.student_email],
              ["Program", values.program],
              ["Unit", `${values.unit_code.toUpperCase()}${values.unit_title ? ` – ${values.unit_title}` : ""}`],
              ["Assessment", `${values.assessment_name} (${values.assessment_type})`],
              ["Submission date", formatDate(values.submission_date)],
              ["AI-use conditions", `${meta.ai_conditions[values.ai_use_condition]}${values.ai_use_details ? ` – ${values.ai_use_details}` : ""}`],
            ]} />
          </Panel>
          <Panel title="Concern" actions={<Button size="sm" variant="ghost" onClick={() => goTo(1)}><Pencil className="size-3.5" /> Edit</Button>}>
            <div className="mb-4 flex flex-wrap gap-1.5">
              {values.categories.map((c) => (
                <span key={c} className="rounded bg-secondary px-2 py-0.5 text-xs font-medium text-fu-navy">{meta.categories[c]}</span>
              ))}
            </div>
            <KeyValue items={[
              ["Observations", <span key="o" className="whitespace-pre-wrap">{values.educator_observations}</span>],
              ["Student AI declaration", values.student_ai_declaration],
              ["Discussion with student", values.student_discussion_notes],
            ]} />
          </Panel>
          <Panel title={`Evidence (${evidence.length})`} actions={<Button size="sm" variant="ghost" onClick={() => goTo(2)}><Pencil className="size-3.5" /> Manage</Button>}>
            {caseId && <EvidenceUploader caseId={caseId} evidence={evidence} canModify={false} onChange={() => undefined} />}
            {!evidence.some((e) => e.evidence_role === "student_submission") && (
              <p className="mt-3 text-sm text-amber-800">No file is tagged as the student submission; most automated checks need one.</p>
            )}
          </Panel>

          <Notice tone="purple" icon={<Sparkles className="size-4" />} title="Before you submit">
            Running the AI analysis is optional and does not submit anything. AI output is decision support only: review the
            findings yourself. Submitting sends this concern to an Academic Integrity Officer for review; it is an allegation for
            review, not a finding of misconduct.
          </Notice>
        </div>
      )}

      <div className="sticky bottom-0 z-20 mt-6 -mx-4 flex flex-wrap items-center justify-between gap-2 border-t border-border bg-white/95 px-4 py-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
        <div className="flex items-center gap-2">
          {step > 0 && <Button variant="outline" onClick={() => goTo(step - 1)}><ArrowLeft className="size-4" /> Back</Button>}
          <Button variant="ghost" disabled={saving} onClick={async () => {
            const e = validate(0, values);
            if (Object.keys(e).length) { setErrors(e); setStep(0); toast.error("Complete the student and assessment details first."); return; }
            if (await saveDraft()) toast.success("Draft saved.");
          }}>
            {saving ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />} Save as draft
          </Button>
        </div>
        <div className="flex items-center gap-2">
          {step < 3 ? (
            <Button onClick={() => goTo(step + 1)} disabled={saving}>
              {step === 1 && (!caseId || dirty) ? "Save and continue" : "Continue"} <ArrowRight className="size-4" />
            </Button>
          ) : (
            <>
              <Button variant="outline" onClick={startAnalysis} disabled={saving || !evidence.length}>
                <Sparkles className="size-4" /> Start AI analysis
              </Button>
              <Button onClick={() => setConfirmSubmit(true)} disabled={saving || !evidence.length}>
                <Send className="size-4" /> {isInfoRequest ? "Resubmit for review" : "Submit for review"}
              </Button>
            </>
          )}
        </div>
      </div>

      <Dialog open={confirmSubmit} onOpenChange={setConfirmSubmit}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Submit concern for authorised review?</DialogTitle>
            <DialogDescription>
              The case will be sent to Academic Integrity Officers and you will no longer be able to edit it unless more
              information is requested. Submitting does not mean misconduct has occurred.
            </DialogDescription>
          </DialogHeader>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
            <li>I have described my observations factually.</li>
            <li>I have reviewed any AI analysis myself and not relied on it alone.</li>
            <li>The evidence uploaded is relevant and necessary.</li>
          </ul>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmSubmit(false)}>Cancel</Button>
            <Button onClick={submit} disabled={saving}>
              {saving ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />} Confirm and submit
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
