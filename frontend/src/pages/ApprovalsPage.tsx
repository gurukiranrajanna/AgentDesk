import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import type { Approval, ApprovalStatus } from "@/lib/types";
import { cn, formatTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, EmptyState, ErrorNote } from "@/components/ui/card";
import { ApprovalReason } from "@/pages/project/ChatPage";

export const approvalsKey = ["approvals"] as const;

const order: Record<ApprovalStatus, number> = { pending: 0, approved: 1, rejected: 1 };
const style: Record<ApprovalStatus, string> = {
  pending: "bg-warning/15 text-warning",
  approved: "bg-success/15 text-success",
  rejected: "bg-destructive/15 text-destructive",
};

/** Pending and recent approvals across every project, pending first (AD-28). */
export function ApprovalsPage() {
  const approvals = useQuery({ queryKey: approvalsKey, queryFn: () => api.approvals.all() });
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects.list });
  const names = useMemo(() => new Map((projects.data ?? []).map((p) => [p.id, p.name])), [projects.data]);
  // The API already puts pending first; keep that order even if it changes.
  const sorted = useMemo(
    () => (approvals.data ?? []).slice().sort((a, b) => order[a.status] - order[b.status]),
    [approvals.data],
  );
  const waiting = sorted.filter((a) => a.status === "pending").length;

  return (
    <div className="mx-auto max-w-3xl space-y-4 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold">Approvals</h1>
        {approvals.isSuccess && (
          <p className="text-sm text-muted-foreground">
            {waiting === 0 ? "Nothing is waiting for you." : `${waiting} waiting for you.`}
          </p>
        )}
      </div>
      <ErrorNote error={approvals.error} />
      {approvals.isSuccess && sorted.length === 0 && <EmptyState title="No approvals yet">Agents ask here before risky steps.</EmptyState>}
      <ul className="space-y-2" aria-label="Approvals">
        {sorted.map((a) => (
          <ApprovalRow key={a.id} approval={a} projectName={names.get(a.project_id)} />
        ))}
      </ul>
    </div>
  );
}

function ApprovalRow({ approval, projectName }: { approval: Approval; projectName?: string }) {
  const client = useQueryClient();
  const settle = () => {
    client.invalidateQueries({ queryKey: approvalsKey });
    client.invalidateQueries({ queryKey: ["project", approval.project_id] });
  };
  const decide = useMutation({
    mutationFn: (yes: boolean) => (yes ? api.approvals.approve(approval.id) : api.approvals.reject(approval.id)),
    onSettled: settle,
  });
  const pending = approval.status === "pending";
  return (
    <li
      aria-label={approval.description}
      className={cn("space-y-2 rounded-md border p-3", pending ? "border-warning/50" : "border-border")}
    >
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge className={style[approval.status]}>{approval.status}</Badge>
        <Link to={`/projects/${approval.project_id}`} className="hover:underline">
          {projectName ?? `Project ${approval.project_id}`}
        </Link>
        <time dateTime={approval.created_at}>{formatTime(approval.created_at)}</time>
        {approval.decided_at && (
          <span>
            decided {formatTime(approval.decided_at)}
            {approval.decided_by_email && ` by ${approval.decided_by_email}`}
            {approval.decided_via === "slack" && " in Slack"}
          </span>
        )}
      </div>
      <p className="text-sm">{approval.description}</p>
      {approval.reason && <ApprovalReason reason={approval.reason} />}
      <div className="flex flex-wrap items-center gap-2">
        {approval.artifact_id && (
          <Link to={`/projects/${approval.project_id}/artifacts/${approval.artifact_id}`} className="text-sm underline-offset-2 hover:underline">
            Open the artifact
          </Link>
        )}
        {pending && (
          <>
            <Button size="sm" className="ml-auto" onClick={() => decide.mutate(true)} disabled={decide.isPending}>
              Approve
            </Button>
            <Button size="sm" variant="outline" onClick={() => decide.mutate(false)} disabled={decide.isPending}>
              Reject
            </Button>
          </>
        )}
      </div>
      <ErrorNote error={decide.error} />
    </li>
  );
}
