"use client";

import Link from "next/link";
import { Suspense, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ChevronLeft, ChevronRight, PlusCircle, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/badges";
import { EmptyState, ErrorState, Loading, NativeSelect, PageHeader, Panel } from "@/components/page";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { CaseSummary, Paged } from "@/lib/types";
import { useApi } from "@/lib/use-api";

const PAGE_SIZE = 20;

function CasesTable() {
  const { user, meta } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const isEducator = user.role === "educator";

  const filters = useMemo(() => ({
    q: params.get("q") ?? "",
    status: params.get("status") ?? "",
    category: params.get("category") ?? "",
    unit: params.get("unit") ?? "",
    assigned_to_me: params.get("assigned_to_me") === "1",
    sort: params.get("sort") ?? "updated_desc",
    page: Number(params.get("page") ?? 1),
  }), [params]);
  const [search, setSearch] = useState(filters.q);
  const [syncedQ, setSyncedQ] = useState(filters.q);
  if (syncedQ !== filters.q) {
    setSyncedQ(filters.q);
    setSearch(filters.q);
  }

  function update(changes: Record<string, string | number | boolean | null>) {
    const next = new URLSearchParams(params.toString());
    Object.entries(changes).forEach(([k, v]) => {
      if (v === null || v === "" || v === false) next.delete(k);
      else next.set(k, v === true ? "1" : String(v));
    });
    if (!("page" in changes)) next.delete("page");
    router.replace(`${pathname}${next.toString() ? `?${next}` : ""}`);
  }

  const { data, error, loading, reload } = useApi(
    () => api<Paged<CaseSummary> & { units: string[] }>("/api/cases", {
      query: { q: filters.q, status: filters.status, category: filters.category, unit: filters.unit,
        assigned_to_me: filters.assigned_to_me || undefined, sort: filters.sort, page: filters.page, page_size: PAGE_SIZE },
    }),
    [filters],
  );

  const statuses = Object.entries(meta.statuses).filter(([k]) => isEducator || k !== "draft");
  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const activeFilters = [filters.q, filters.status, filters.category, filters.unit, filters.assigned_to_me].some(Boolean);

  return (
    <>
      <PageHeader
        title="Case management"
        description={isEducator
          ? "Integrity concerns you have created. Drafts are visible only to you until submitted for review."
          : "All concerns submitted for review. Only authorised officers can change official case statuses or record decisions."}
        actions={isEducator && (
          <Button size="lg" render={<Link href="/cases/new" />}><PlusCircle className="size-4" /> Create New Integrity Case</Button>
        )}
      />

      <Panel bodyClassName="p-0">
        <form
          className="grid grid-cols-1 gap-3 border-b border-border p-4 md:grid-cols-2 xl:grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))_auto]"
          onSubmit={(e) => { e.preventDefault(); update({ q: search.trim() }); }}
          role="search"
        >
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted-foreground" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} className="h-9 bg-white pl-8"
              placeholder="Search case ID, student ID or name, unit…" aria-label="Search cases" />
          </div>
          <NativeSelect aria-label="Filter by status" value={filters.status} onChange={(e) => update({ status: e.target.value })}>
            <option value="">All statuses</option>
            {statuses.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </NativeSelect>
          <NativeSelect aria-label="Filter by category" value={filters.category} onChange={(e) => update({ category: e.target.value })}>
            <option value="">All categories</option>
            {Object.entries(meta.categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </NativeSelect>
          <NativeSelect aria-label="Filter by unit" value={filters.unit} onChange={(e) => update({ unit: e.target.value })}>
            <option value="">All units</option>
            {(data?.units ?? (filters.unit ? [filters.unit] : [])).map((u) => <option key={u} value={u}>{u}</option>)}
          </NativeSelect>
          <NativeSelect aria-label="Sort" value={filters.sort} onChange={(e) => update({ sort: e.target.value })}>
            <option value="updated_desc">Last updated (newest)</option>
            <option value="updated_asc">Last updated (oldest)</option>
            <option value="created_desc">Created (newest)</option>
            <option value="submission_desc">Submission date</option>
            <option value="reference_asc">Case ID</option>
          </NativeSelect>
          <div className="flex items-center gap-2">
            <Button type="submit" variant="secondary" className="h-9">Search</Button>
            {activeFilters && (
              <Button type="button" variant="ghost" className="h-9" onClick={() => router.replace(pathname)}>
                <X className="size-4" /> Clear
              </Button>
            )}
          </div>
          {user.role === "integrity_officer" && (
            <label className="flex items-center gap-2 text-sm text-slate-700 md:col-span-2 xl:col-span-6">
              <input type="checkbox" className="size-4 accent-[var(--fu-navy)]" checked={filters.assigned_to_me}
                onChange={(e) => update({ assigned_to_me: e.target.checked })} />
              Only cases assigned to me
            </label>
          )}
        </form>

        {error ? (
          <div className="p-4"><ErrorState message={error} onRetry={reload} /></div>
        ) : loading && !data ? (
          <Loading />
        ) : !data?.items.length ? (
          <EmptyState title="No cases match these filters"
            description={activeFilters ? "Try clearing or changing the filters." : isEducator ? "Create a case to record a potential integrity concern." : "Submitted concerns will appear here."} />
        ) : (
          <div className={loading ? "opacity-60 transition-opacity" : undefined}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-sm">
                <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Case ID</th>
                    <th className="px-3 py-2.5 font-medium">Student ID</th>
                    <th className="px-3 py-2.5 font-medium">Student name</th>
                    <th className="px-3 py-2.5 font-medium">Unit</th>
                    <th className="px-3 py-2.5 font-medium">Concern category</th>
                    <th className="px-3 py-2.5 font-medium">Submitted</th>
                    <th className="px-3 py-2.5 font-medium">Assigned officer</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Last updated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((c) => (
                    <tr key={c.id} className="cursor-pointer border-t border-border hover:bg-accent/40"
                      onClick={() => router.push(`/cases/${c.id}`)}>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <Link href={`/cases/${c.id}`} onClick={(e) => e.stopPropagation()}
                            className="whitespace-nowrap font-mono text-xs font-medium text-fu-royal hover:underline">
                            {c.reference}
                          </Link>
                        </div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-xs text-slate-700">{c.student_number}</td>
                      <td className="px-3 py-2.5 font-medium text-foreground whitespace-nowrap">{c.student_name}</td>
                      <td className="px-3 py-2.5 text-slate-700">{c.unit_code}</td>
                      <td className="px-3 py-2.5 text-slate-700">{c.category_labels.join(", ") || "—"}</td>
                      <td className="px-3 py-2.5 whitespace-nowrap text-slate-700">{formatDate(c.submission_date)}</td>
                      <td className="px-3 py-2.5 text-slate-700 whitespace-nowrap">{c.assigned_officer?.full_name.replace(/\s*\(.*\)$/, "") ?? <span className="text-muted-foreground">Unassigned</span>}</td>
                      <td className="px-3 py-2.5"><StatusBadge status={c.status} label={c.status_label} /></td>
                      <td className="px-4 py-2.5 whitespace-nowrap text-xs text-muted-foreground">{formatDate(c.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex flex-col items-center justify-between gap-2 border-t border-border px-4 py-3 text-sm text-muted-foreground sm:flex-row">
              <span>
                Showing {(filters.page - 1) * PAGE_SIZE + 1}–{Math.min(filters.page * PAGE_SIZE, data.total)} of {data.total} case{data.total === 1 ? "" : "s"}
              </span>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="outline" disabled={filters.page <= 1} onClick={() => update({ page: filters.page - 1 })}>
                  <ChevronLeft className="size-4" /> Previous
                </Button>
                <span>Page {filters.page} of {totalPages}</span>
                <Button size="sm" variant="outline" disabled={filters.page >= totalPages} onClick={() => update({ page: filters.page + 1 })}>
                  Next <ChevronRight className="size-4" />
                </Button>
              </div>
            </div>
          </div>
        )}
      </Panel>
    </>
  );
}

export default function CasesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <CasesTable />
    </Suspense>
  );
}
