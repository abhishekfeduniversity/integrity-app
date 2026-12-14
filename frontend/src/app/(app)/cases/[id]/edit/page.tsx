"use client";

import { useParams } from "next/navigation";
import { CaseWizard } from "@/components/case-wizard";
import { ErrorState, Loading, Notice } from "@/components/page";
import { api } from "@/lib/api";
import type { CaseDetail } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export default function EditCasePage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useApi(() => api<CaseDetail>(`/api/cases/${id}`), [id]);
  if (loading && !data) return <Loading />;
  if (error || !data) return <ErrorState message={error ?? "Case not found."} onRetry={reload} />;
  if (!data.permissions?.edit) {
    return <Notice tone="warning" title="This case can no longer be edited">
      Cases can be edited by their author while in draft or when additional information has been requested.
    </Notice>;
  }
  return <CaseWizard existing={data} />;
}
