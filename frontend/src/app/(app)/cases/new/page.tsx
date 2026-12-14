"use client";

import { CaseWizard } from "@/components/case-wizard";
import { Notice } from "@/components/page";
import { useSession } from "@/lib/session";

export default function NewCasePage() {
  const { user } = useSession();
  if (user.role !== "educator") {
    return <Notice tone="warning">Only educators can create new integrity cases.</Notice>;
  }
  return <CaseWizard />;
}
