export function formatDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "—";
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("en-AU", {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function relativeTime(value: string): string {
  const diff = (Date.now() - new Date(value).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} d ago`;
  return formatDate(value);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export const ROLE_LABELS: Record<string, string> = {
  educator: "Educator",
  integrity_officer: "Academic Integrity Officer",
  admin: "Administrator",
};

const ACTION_LABELS: Record<string, string> = {
  "case.created": "created the case",
  "case.updated": "updated case details",
  "case.submitted": "submitted the case for review",
  "case.status_changed": "changed the case status",
  "case.assigned": "changed the assigned officer",
  "case.decision_recorded": "recorded an authorised outcome",
  "case.comment_added": "added a comment",
  "case.deleted": "deleted a draft case",
  "evidence.uploaded": "uploaded evidence",
  "evidence.deleted": "removed evidence",
  "evidence.updated": "updated evidence details",
  "evidence.downloaded": "downloaded evidence",
  "evidence.viewed": "viewed evidence",
  "evidence.rejected": "had an upload rejected",
  "analysis.requested": "requested an AI analysis",
  "analysis.completed": "AI analysis completed",
  "report.generated": "generated a PDF report",
  "report.downloaded": "downloaded a report",
  "auth.login": "signed in",
  "auth.logout": "signed out",
  "auth.login_failed": "failed sign-in attempt",
  "auth.account_locked": "account locked",
  "auth.password_changed": "changed password",
  "user.created": "created a user",
  "user.updated": "updated a user",
  "user.password_reset": "reset a password",
  "settings.updated": "updated a setting",
  "policy.uploaded": "uploaded a policy document",
  "policy.retired": "retired a policy document",
  "policy.reinstated": "reinstated a policy document",
  "policy.reindexed": "re-indexed the policy knowledge base",
  "assistant.question": "asked the assistant a question",
  "retention.applied": "applied the retention policy",
};

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action.replace(/[._]/g, " ");
}
