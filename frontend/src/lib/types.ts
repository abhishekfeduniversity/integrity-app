export type Role = "educator" | "integrity_officer" | "admin";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  department: string | null;
  is_active: boolean;
  last_login_at: string | null;
  locked?: boolean;
}

export interface UserRef {
  id: number;
  full_name: string;
}

export interface Meta {
  statuses: Record<string, string>;
  stages: Record<string, string>;
  categories: Record<string, string>;
  evidence_roles: Record<string, string>;
  ai_conditions: Record<string, string>;
  outcomes: Record<string, string>;
  assessment_types: string[];
  ai_provider: { name: string; model: string | null; external: boolean; reason: string };
  embedding_provider: string;
  demo_mode: boolean;
  max_upload_mb: number;
}

export interface CaseSummary {
  id: number;
  reference: string;
  status: string;
  status_label: string;
  stage: string;
  stage_label: string;
  student_number: string;
  student_name: string;
  unit_code: string;
  assessment_name: string;
  categories: string[];
  category_labels: string[];
  submission_date: string | null;
  created_by: UserRef;
  assigned_officer: UserRef | null;
  created_at: string;
  updated_at: string;
  submitted_at: string | null;
  is_sample: boolean;
}

export interface CasePermissions {
  edit: boolean;
  delete: boolean;
  submit: boolean;
  upload_evidence: boolean;
  run_analysis: boolean;
  change_status: boolean;
  allowed_transitions: string[];
  assign: boolean;
  record_decision: boolean;
  comment: boolean;
  view_officer_comments: boolean;
  generate_report: boolean;
}

export interface CaseDetail extends CaseSummary {
  student: { student_number: string; full_name: string; email: string | null; program: string | null; is_synthetic: boolean };
  assessment: {
    unit_code: string;
    unit_title: string | null;
    name: string;
    assessment_type: string;
    instructions: string | null;
    ai_use_condition: string;
    ai_use_details: string | null;
  };
  other_category_description: string | null;
  educator_observations: string | null;
  student_ai_declaration: string | null;
  student_discussion_notes: string | null;
  outcome: string | null;
  outcome_label: string | null;
  outcome_rationale: string | null;
  outcome_actions: string | null;
  decided_by: UserRef | null;
  decided_at: string | null;
  closed_at: string | null;
  permissions?: CasePermissions;
}

export interface CaseInput {
  student_number: string;
  student_name: string;
  student_email: string | null;
  program: string | null;
  unit_code: string;
  unit_title: string | null;
  assessment_name: string;
  assessment_type: string;
  submission_date: string | null;
  assessment_instructions: string | null;
  ai_use_condition: string;
  ai_use_details: string | null;
  categories: string[];
  other_category_description: string | null;
  educator_observations: string | null;
  student_ai_declaration: string | null;
  student_discussion_notes: string | null;
}

export interface Evidence {
  id: number;
  case_id: number;
  original_filename: string;
  mime_type: string;
  file_type: "pdf" | "docx" | "txt" | "image";
  size_bytes: number;
  sha256: string;
  evidence_role: string;
  description: string | null;
  processing_status: "pending" | "processing" | "extracted" | "no_text" | "failed";
  processing_error: string | null;
  uploaded_by: UserRef;
  created_at: string;
  word_count: number | null;
  page_count: number | null;
  extraction_method: string | null;
  metadata: Record<string, string | number>;
  text?: string;
  case_reference?: string;
  case_status?: string;
  warning?: string;
}

export interface EvidenceRef {
  evidence_file_id: number | null;
  filename: string;
  excerpt: string;
  char_start?: number | null;
  char_end?: number | null;
  comparison_file_id?: number;
  comparison_filename?: string;
  comparison_excerpt?: string;
  words?: number;
  exact_ratio?: number;
  quoted?: boolean;
  citation_nearby?: string | null;
  label?: string;
  status?: string;
  matched_title?: string | null;
}

export interface Finding {
  id: number;
  key: string;
  category: string;
  category_label: string;
  analyser: string;
  evidence_basis: "verified_observation" | "possible_interpretation" | "unsupported_assumption";
  title: string;
  detail: string;
  severity: "informational" | "low" | "moderate" | "significant";
  evidence_refs: EvidenceRef[];
  metrics: Record<string, unknown>;
}

export interface Citation {
  key: string;
  chunk_id: number;
  document_id: number;
  policy_title: string;
  policy_code: string | null;
  version_label: string;
  is_current: boolean;
  section: string | null;
  clause: string | null;
  page: number | null;
  source_url: string | null;
  verification_status?: string;
  excerpt: string;
  relevance?: number;
  contexts?: string[];
}

export interface AnalysisReport {
  case_overview: string;
  evidence_summary: { evidence_file_id: number; filename: string; role: string; summary: string }[];
  category_assessments: {
    category: string;
    label: string;
    raised_by_educator: boolean;
    indicator_strength: "no_indicators_found" | "limited" | "moderate" | "substantial";
    summary: string;
    supporting_finding_keys: string[];
    policy_keys: string[];
  }[];
  observations: { statement: string; basis: Finding["evidence_basis"]; finding_keys: string[] }[];
  policy_references: { key: string; relevance: string }[];
  alternative_explanations: { explanation: string; finding_keys: string[] }[];
  missing_information: string[];
  confidence: { level: "low" | "moderate" | "high"; rationale: string };
  limitations: string[];
  next_steps: string[];
  generated_by: string;
  validation_notes: string[];
}

export interface ReferenceCheck {
  submission_file_id: number;
  index: number;
  raw: string;
  first_author: string | null;
  year: string | null;
  title: string | null;
  doi: string | null;
  url: string | null;
  verification: { status: string; note?: string; matched_title?: string; matched_year?: number; title_similarity?: number };
}

export interface Analysis {
  id: number;
  case_id: number;
  status: "queued" | "running" | "completed" | "failed";
  llm_provider: string;
  llm_model: string | null;
  embedding_provider: string;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  finding_count: number;
  report?: AnalysisReport | null;
  policy_versions?: string[];
  citations?: Citation[];
  reference_checks?: ReferenceCheck[];
  overlap_summary?: {
    submission_file_id: number;
    comparison_file_id: number;
    comparison_filename: string;
    relation: string;
    coverage: number;
    passages: number;
    unacknowledged_passages: number;
    matched_words: number;
    submission_words: number;
  }[];
  analysers_run?: string[];
  findings?: Finding[];
}

export interface Comment {
  id: number;
  body: string;
  visibility: "shared" | "officers_only";
  author: UserRef;
  author_role: Role;
  created_at: string;
}

export interface StatusHistory {
  id: number;
  from_status: string | null;
  to_status: string;
  from_label: string | null;
  to_label: string;
  changed_by: UserRef;
  note: string | null;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  case_id: number | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  actor: UserRef | null;
  created_at: string;
}

export interface ReportFile {
  id: number;
  case_id: number;
  case_reference: string;
  analysis_id: number | null;
  generated_by: UserRef;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface PolicyDoc {
  id: number;
  title: string;
  policy_code: string | null;
  document_type: string;
  source_url: string | null;
  version_label: string;
  approval_date: string | null;
  is_current: boolean;
  supersedes_id: number | null;
  superseded_at: string | null;
  original_filename: string | null;
  verification_status: "official_source" | "requires_verification";
  status: "processing" | "ready" | "failed";
  error: string | null;
  chunk_count: number;
  embedding_provider: string | null;
  created_at: string;
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  meta: { clarifying_questions?: string[]; provider?: string; grounded?: boolean };
  created_at: string;
  citations: Citation[];
}

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
