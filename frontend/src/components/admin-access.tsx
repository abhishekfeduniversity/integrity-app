import { ShieldAlert } from "lucide-react";
import { Notice } from "@/components/page";

/** Friendly notice shown when the signed-in user's role cannot use a page (the API enforces this too). */
export function NoAccess({ title }: { title?: string }) {
  return (
    <div className="mx-auto max-w-2xl py-10">
      {title && <h1 className="mb-4 text-2xl font-semibold text-fu-navy">{title}</h1>}
      <Notice tone="warning" title="You do not have access to this page." icon={<ShieldAlert className="size-4" />}>
        This area is restricted to specific roles. Contact an administrator if you believe you need access.
      </Notice>
    </div>
  );
}
