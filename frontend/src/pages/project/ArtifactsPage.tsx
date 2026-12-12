import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { keys, useProjectId } from "@/lib/hooks";
import type { Artifact, ArtifactState } from "@/lib/types";
import { formatTime } from "@/lib/utils";
import { ArtifactStateBadge } from "@/components/ArtifactStateBadge";
import { EmptyState, ErrorNote } from "@/components/ui/card";
import { Select } from "@/components/ui/input";

/** Every document and code file the project's agents and you have made, with its state (AD-105). */
export function ArtifactsPage() {
  const pid = useProjectId();
  const [state, setState] = useState<ArtifactState | "">("");
  const artifacts = useQuery({ queryKey: keys.artifacts(pid), queryFn: () => api.artifacts.list(pid) });
  const shown = (artifacts.data ?? []).filter((a) => !state || a.state === state);

  return (
    <div className="space-y-4 p-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-lg font-semibold">Artifacts</h1>
        <label className="flex items-center gap-2 text-sm">
          Show
          <Select className="w-36" value={state} onChange={(e) => setState(e.target.value as ArtifactState | "")}>
            <option value="">All states</option>
            <option value="draft">Draft</option>
            <option value="reviewed">Reviewed</option>
            <option value="approved">Approved</option>
          </Select>
        </label>
      </div>
      <ErrorNote error={artifacts.error} />
      {artifacts.isSuccess && shown.length === 0 && (
        <EmptyState title={state ? "No artifacts in this state" : "No artifacts yet"}>
          Agents save documents and code here as they work.
        </EmptyState>
      )}
      <ul className="divide-y divide-border rounded-md border border-border" aria-label="Artifacts">
        {shown.map((a) => (
          <ArtifactRow key={a.id} artifact={a} />
        ))}
      </ul>
    </div>
  );
}

export function ArtifactRow({ artifact }: { artifact: Artifact }) {
  return (
    <li aria-label={artifact.title}>
      <Link to={`/projects/${artifact.project_id}/artifacts/${artifact.id}`} className="flex items-center gap-3 p-3 hover:bg-muted">
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">{artifact.title}</span>
          <span className="text-xs text-muted-foreground">
            {artifact.kind === "code" ? "Code" : "Document"}
            {artifact.current_version_number ? ` · version ${artifact.current_version_number}` : ""} · updated{" "}
            {formatTime(artifact.updated_at)}
          </span>
        </span>
        <ArtifactStateBadge state={artifact.state} />
      </Link>
    </li>
  );
}
