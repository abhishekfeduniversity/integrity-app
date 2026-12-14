"use client";

import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenText,
  ClipboardList,
  FilePenLine,
  Gavel,
  Inbox,
  MessageSquareText,
  PlusCircle,
  SearchCheck,
  UserCheck,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { SampleBadge, StatusBadge } from "@/components/badges";
import { EmptyState, ErrorState, Loading, PageHeader, Panel, StatCard } from "@/components/page";
import { api } from "@/lib/api";
import { brand } from "@/lib/brand";
import { actionLabel, formatDate, relativeTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { CaseSummary } from "@/lib/types";
import { useApi } from "@/lib/use-api";

interface Dashboard {
  role: string;
  cards: Record<string, number>;
  status_distribution?: { status: string; label: string; count: number }[];
  category_distribution?: { category: string; label: string; count: number }[];
  recent_cases?: CaseSummary[];
  recent_activity: { id: number; action: string; case_id: number | null; case_reference: string | null; actor: string; created_at: string }[];
  has_sample_data?: boolean;
}

const STATUS_COLOURS: Record<string, string> = {
  draft: "#94a3b8",
  submitted: "#2563eb",
  awaiting_review: "#4f46e5",
  additional_information_required: "#f29912",
  under_investigation: brand.colours.purple,
  referred: "#ea580c",
  resolved: brand.colours.mintDark,
  closed: "#a1a1aa",
};

function ActivityList({ items }: { items: Dashboard["recent_activity"] }) {
  if (!items.length) return <EmptyState title="No recent activity" />;
  return (
    <ol className="flex flex-col">
      {items.map((a) => (
        <li key={a.id} className="flex gap-3 border-b border-border py-2.5 last:border-0">
          <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-fu-royal" aria-hidden />
          <div className="min-w-0 text-sm">
            <span className="font-medium text-fu-navy">{a.actor.replace(/\s*\(.*\)$/, "")}</span>{" "}
            <span className="text-slate-700">{actionLabel(a.action)}</span>
            {a.case_reference && a.case_id && (
              <>
                {" · "}
                <Link href={`/cases/${a.case_id}`} className="font-mono text-xs text-fu-royal hover:underline">
                  {a.case_reference}
                </Link>
              </>
            )}
            <div className="text-xs text-muted-foreground">{relativeTime(a.created_at)}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

function AdminDashboard({ data }: { data: Dashboard }) {
  const c = data.cards;
  return (
    <>
      <PageHeader title="Administration overview" description="Application usage and configuration. Administrators do not have access to identifiable case records." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatCard label="User accounts" value={c.users} href="/admin/users" />
        <StatCard label="Active users (30 days)" value={c.active_users_30d} accent="royal" />
        <StatCard label="Cases (all time)" value={c.total_cases} accent="purple" href="/analytics" />
        <StatCard label="AI analyses (30 days)" value={c.analyses_30d} accent="mint" />
        <StatCard label="Assistant questions (30 days)" value={c.assistant_questions_30d} accent="slate" />
        <StatCard label="Current policy documents" value={c.policies_current} accent="amber" href="/policies" />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Panel title="Recent system activity" className="lg:col-span-2"
          actions={<Button size="sm" variant="outline" render={<Link href="/admin/audit" />}>Full audit log</Button>}>
          <ActivityList items={data.recent_activity} />
        </Panel>
        <Panel title="Administration">
          <div className="flex flex-col gap-2">
            {[
              ["/admin/users", "Manage users and roles"],
              ["/policies", "Manage policy documents"],
              ["/admin/settings", "Application settings"],
              ["/analytics", "Aggregate case statistics"],
            ].map(([href, label]) => (
              <Link key={href} href={href} className="flex items-center justify-between rounded-md border border-border px-3 py-2.5 text-sm font-medium text-fu-navy hover:bg-accent">
                {label} <ArrowRight className="size-4 text-fu-royal" />
              </Link>
            ))}
          </div>
        </Panel>
      </div>
    </>
  );
}

export default function DashboardPage() {
  const { user } = useSession();
  const { data, error, loading, reload } = useApi(() => api<Dashboard>("/api/dashboard"));
  if (loading && !data) return <Loading />;
  if (error || !data) return <ErrorState message={error ?? "Unable to load dashboard."} onRetry={reload} />;
  if (data.role === "admin") return <AdminDashboard data={data} />;

  const isEducator = user.role === "educator";
  const c = data.cards;
  const displayName = user.full_name.replace(/\s*\(.*\)$/, "");

  return (
    <>
      <PageHeader
        eyebrow={isEducator ? "Educator workspace" : "Academic Integrity Officer workspace"}
        title={`Welcome back, ${displayName}`}
        description={isEducator
          ? "Document potential academic integrity concerns, review automated evidence analysis and track concerns you have submitted."
          : "Review submitted concerns, examine evidence and record authorised decisions."}
        actions={
          isEducator ? (
            <Button size="lg" render={<Link href="/cases/new" />}>
              <PlusCircle className="size-4" /> Create New Integrity Case
            </Button>
          ) : (
            <Button size="lg" render={<Link href="/cases?assigned_to_me=1" />}>
              <UserCheck className="size-4" /> My assigned cases
            </Button>
          )
        }
      />

      {data.has_sample_data && (
        <div className="mb-4 flex items-center gap-2 text-xs text-muted-foreground">
          <SampleBadge /> Includes synthetic sample cases for demonstration. No real student data is used.
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <StatCard label={isEducator ? "Cases submitted" : "Cases received"} value={c.total} icon={<ClipboardList className="size-4" />} href="/cases" />
        <StatCard label="Awaiting review" value={c.awaiting_review} accent="royal" icon={<Inbox className="size-4" />} href="/cases?status=awaiting_review" />
        <StatCard label="Under investigation" value={c.under_investigation} accent="purple" icon={<SearchCheck className="size-4" />} href="/cases?status=under_investigation" />
        <StatCard label="Info required" value={c.info_required} accent="amber" icon={<AlertTriangle className="size-4" />} href="/cases?status=additional_information_required" />
        <StatCard label="Resolved / closed" value={c.resolved} accent="mint" icon={<Gavel className="size-4" />} href="/cases?status=resolved" />
        {isEducator ? (
          <StatCard label="Draft reports" value={c.drafts} accent="slate" icon={<FilePenLine className="size-4" />} href="/cases?status=draft" />
        ) : (
          <StatCard label="Unassigned" value={c.unassigned ?? 0} accent="slate" icon={<UserCheck className="size-4" />} hint={`${c.assigned_to_me ?? 0} open & assigned to you`} href="/cases" />
        )}
      </div>

      {isEducator && c.info_required > 0 && (
        <div className="mt-4 flex items-center justify-between gap-3 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          <span className="flex items-center gap-2"><AlertTriangle className="size-4" />
            {c.info_required} case{c.info_required > 1 ? "s require" : " requires"} additional information from you.</span>
          <Link href="/cases?status=additional_information_required" className="font-medium underline">Review</Link>
        </div>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Panel title="Recent cases" className="xl:col-span-2" bodyClassName="p-0"
          actions={<Button size="sm" variant="outline" render={<Link href="/cases" />}>View all</Button>}>
          {data.recent_cases?.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="px-5 py-2 font-medium">Case</th>
                    <th className="px-3 py-2 font-medium">Student</th>
                    <th className="px-3 py-2 font-medium">Unit</th>
                    <th className="px-3 py-2 font-medium">Concern</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="px-5 py-2 text-right font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_cases.map((cs) => (
                    <tr key={cs.id} className="border-t border-border hover:bg-accent/40">
                      <td className="px-5 py-2.5">
                        <Link href={`/cases/${cs.id}`} className="whitespace-nowrap font-mono text-xs font-medium text-fu-royal hover:underline">{cs.reference}</Link>
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-medium text-foreground">{cs.student_name}</div>
                        <div className="text-xs text-muted-foreground">{cs.student_number}</div>
                      </td>
                      <td className="px-3 py-2.5 text-slate-700">{cs.unit_code}</td>
                      <td className="px-3 py-2.5 text-slate-700">{cs.category_labels.join(", ")}</td>
                      <td className="px-3 py-2.5"><StatusBadge status={cs.status} label={cs.status_label} /></td>
                      <td className="px-5 py-2.5 text-right text-xs text-muted-foreground">{formatDate(cs.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState title="No cases yet" description={isEducator ? "Create your first integrity case to begin." : "Submitted concerns will appear here."}
              action={isEducator ? <Button render={<Link href="/cases/new" />}><PlusCircle className="size-4" /> Create case</Button> : undefined} />
          )}
        </Panel>

        <Panel title="Recent activity">
          <ActivityList items={data.recent_activity} />
        </Panel>

        <Panel title="Case status distribution">
          {data.status_distribution?.length ? (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={data.status_distribution} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid horizontal={false} stroke="#e5e7eb" />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="label" width={150} tick={{ fontSize: 11 }} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} />
                <Bar dataKey="count" name="Cases" radius={[0, 3, 3, 0]}>
                  {data.status_distribution.map((s) => <Cell key={s.status} fill={STATUS_COLOURS[s.status] ?? brand.colours.navy} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : <EmptyState title="No data yet" />}
        </Panel>

        <Panel title="Concern categories">
          {data.category_distribution?.length ? (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={data.category_distribution} layout="vertical" margin={{ left: 8, right: 16 }}>
                <CartesianGrid horizontal={false} stroke="#e5e7eb" />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="label" width={150} tick={{ fontSize: 11 }} />
                <Tooltip cursor={{ fill: "#f1f5f9" }} />
                <Bar dataKey="count" name="Cases" fill={brand.colours.navy} radius={[0, 3, 3, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <EmptyState title="No data yet" />}
        </Panel>

        <Panel title="Quick actions">
          <div className="grid gap-2">
            {isEducator && (
              <Link href="/cases/new" className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5 text-sm hover:bg-accent">
                <PlusCircle className="size-4 text-fu-royal" /> <span className="font-medium text-fu-navy">Create a new integrity case</span>
              </Link>
            )}
            <Link href="/assistant" className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5 text-sm hover:bg-accent">
              <MessageSquareText className="size-4 text-fu-royal" /> <span className="font-medium text-fu-navy">Ask the policy assistant</span>
            </Link>
            <Link href="/policies" className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5 text-sm hover:bg-accent">
              <BookOpenText className="size-4 text-fu-royal" /> <span className="font-medium text-fu-navy">Browse University policies</span>
            </Link>
            <Link href={isEducator ? "/cases?status=draft" : "/cases"} className="flex items-center gap-3 rounded-md border border-border px-3 py-2.5 text-sm hover:bg-accent">
              <ClipboardList className="size-4 text-fu-royal" /> <span className="font-medium text-fu-navy">{isEducator ? "Continue a draft" : "Browse all cases"}</span>
            </Link>
          </div>
        </Panel>
      </div>
    </>
  );
}
