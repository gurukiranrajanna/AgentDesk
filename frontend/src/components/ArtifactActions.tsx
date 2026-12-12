import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Artifact } from "@/lib/types";
import { Button } from "./ui/button";
import { ErrorNote } from "./ui/card";

export const pendingApprovalsKey = (pid: number) => ["project", pid, "approvals", "pending"] as const;

export function usePendingApprovals(pid: number) {
  return useQuery({ queryKey: pendingApprovalsKey(pid), queryFn: () => api.approvals.list(pid, "pending") });
}

/**
 * Approve or reject an artifact, in its viewer and on its task card (AD-106). Approving signs off the
 * pending approval for it, opening one first if nobody asked yet (AD-23); rejecting declines that
 * approval and sends the artifact back to draft for more work.
 */
export function ArtifactActions({ artifact, compact = false }: { artifact: Artifact; compact?: boolean }) {
  const pid = artifact.project_id;
  const client = useQueryClient();
  const pending = usePendingApprovals(pid);
  const request = pending.data?.find((a) => a.artifact_id === artifact.id);
  const done = () => client.invalidateQueries({ queryKey: ["project", pid] });

  const approve = useMutation({
    mutationFn: async () => {
      let id = request?.id;
      if (id === undefined) id = (await api.artifacts.setState(pid, artifact.id, "approved")).approval_id ?? undefined;
      if (id !== undefined) await api.approvals.approve(id);
    },
    onSettled: done,
  });
  const reject = useMutation({
    mutationFn: async () => {
      if (request) await api.approvals.reject(request.id);
      await api.artifacts.setState(pid, artifact.id, "draft");
    },
    onSettled: done,
  });
  const move = useMutation({
    mutationFn: (state: "reviewed" | "draft") => api.artifacts.setState(pid, artifact.id, state),
    onSettled: done,
  });
  const busy = approve.isPending || reject.isPending || move.isPending;
  const size = compact ? "sm" : "default";
  const name = `“${artifact.title}”`;

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        {artifact.state === "draft" && (
          <Button size={size} variant="outline" disabled={busy} onClick={() => move.mutate("reviewed")} aria-label={`Mark ${name} reviewed`}>
            Mark reviewed
          </Button>
        )}
        {artifact.state === "reviewed" && (
          <>
            <Button size={size} disabled={busy} onClick={() => approve.mutate()} aria-label={`Approve ${name}`}>
              Approve
            </Button>
            <Button size={size} variant="outline" disabled={busy} onClick={() => reject.mutate()} aria-label={`Reject ${name}`}>
              Reject
            </Button>
          </>
        )}
        {artifact.state === "approved" && !compact && (
          <Button size={size} variant="ghost" disabled={busy} onClick={() => move.mutate("draft")}>
            Reopen as draft
          </Button>
        )}
        {request && !compact && <span className="text-sm text-muted-foreground">Waiting for your sign-off.</span>}
      </div>
      <ErrorNote error={approve.error ?? reject.error ?? move.error} />
    </div>
  );
}
