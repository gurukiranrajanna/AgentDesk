import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { keys, useAgents, useProjectId } from "@/lib/hooks";
import type { ArtifactDetail, ArtifactVersion } from "@/lib/types";
import { cn, formatTime } from "@/lib/utils";
import { ArtifactStateBadge } from "@/components/ArtifactStateBadge";
import { Button } from "@/components/ui/button";
import { Card, ErrorNote } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";

/** One artifact: read it, edit it into a new version, and look back through its versions (AD-25). */
export function ArtifactPage() {
  const pid = useProjectId();
  const id = Number(useParams().artifactId);
  const client = useQueryClient();
  const artifact = useQuery({ queryKey: keys.artifact(pid, id), queryFn: () => api.artifacts.get(pid, id) });
  const versions = useQuery({ queryKey: [...keys.artifact(pid, id), "versions"], queryFn: () => api.artifacts.versions(pid, id) });
  const [viewing, setViewing] = useState<number | null>(null); // a version number, or null for the current one
  const [draft, setDraft] = useState<string | null>(null); // the text being edited, or null when not editing

  const refresh = () => {
    client.invalidateQueries({ queryKey: keys.artifacts(pid) }); // covers this artifact and its versions
    client.invalidateQueries({ queryKey: ["project", pid, "approvals"] });
    client.invalidateQueries({ queryKey: ["project", pid, "summary"] });
  };
  const save = useMutation({
    mutationFn: (content: string) => api.artifacts.saveVersion(pid, id, content),
    onSuccess: () => {
      setDraft(null);
      setViewing(null);
      refresh();
    },
  });

  if (artifact.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (artifact.isError) return <div className="p-6"><ErrorNote error={artifact.error} /></div>;

  const a = artifact.data;
  const old = viewing !== null && viewing !== a.current_version_number ? versions.data?.find((v) => v.version_number === viewing) : undefined;
  const shown = old ? old.content : a.content;

  return (
    <div className="grid gap-6 p-6 lg:grid-cols-[1fr_16rem]">
      <div className="min-w-0 space-y-4">
        <Link to={`/projects/${pid}/artifacts`} className="text-sm text-muted-foreground hover:underline">
          ← Artifacts
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold">{a.title}</h1>
          <ArtifactStateBadge state={a.state} />
          <span className="text-sm text-muted-foreground">
            {a.kind === "code" ? "Code" : "Document"} · version {a.current_version_number ?? 0}
          </span>
          {a.task_id && (
            <Link to={`/projects/${pid}/tasks/${a.task_id}`} className="text-sm underline-offset-2 hover:underline">
              Task #{a.task_id}
            </Link>
          )}
        </div>
        <ArtifactActions artifact={a} onChanged={refresh} />
        {draft !== null ? (
          <div className="space-y-2">
            <Textarea
              aria-label="Artifact text"
              className={cn("min-h-96", a.kind === "code" && "font-mono")}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">Saving makes a new version and puts the artifact back to draft for review.</p>
            <ErrorNote error={save.error} />
            <div className="flex gap-2">
              <Button onClick={() => save.mutate(draft)} disabled={save.isPending || draft === a.content}>
                Save new version
              </Button>
              <Button variant="ghost" onClick={() => setDraft(null)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <>
            {old && (
              <div role="status" className="flex flex-wrap items-center gap-2 rounded-md bg-accent p-2 text-sm">
                You're looking at version {old.version_number} from {formatTime(old.created_at)}.
                <Button size="sm" variant="outline" onClick={() => setDraft(old.content)}>
                  Restore this version
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setViewing(null)}>
                  Back to current
                </Button>
              </div>
            )}
            <Card className="p-0">
              <pre
                aria-label="Artifact content"
                className={cn("max-h-[70vh] overflow-auto whitespace-pre-wrap break-words p-4 text-sm", a.kind === "code" ? "font-mono" : "font-sans")}
              >
                {shown || <span className="text-muted-foreground">This artifact is empty.</span>}
              </pre>
            </Card>
            {!old && (
              <Button variant="outline" onClick={() => setDraft(a.content)}>
                Edit
              </Button>
            )}
          </>
        )}
      </div>
      <VersionHistory
        versions={versions.data ?? []}
        current={a.current_version_number}
        viewing={viewing ?? a.current_version_number}
        onPick={(n) => {
          setDraft(null);
          setViewing(n);
        }}
      />
    </div>
  );
}

/** Buttons that move the artifact between states; filled in by AD-106. */
export function ArtifactActions(_: { artifact: ArtifactDetail; onChanged: () => void }) {
  return null;
}

function VersionHistory({
  versions,
  current,
  viewing,
  onPick,
}: {
  versions: ArtifactVersion[];
  current: number | null;
  viewing: number | null;
  onPick: (n: number) => void;
}) {
  const pid = useProjectId();
  const agents = useAgents(pid);
  const byId = new Map((agents.data ?? []).map((x) => [x.id, x]));
  return (
    <aside aria-label="Version history" className="space-y-2">
      <h2 className="text-sm font-semibold">Versions</h2>
      <ol className="space-y-1">
        {versions.map((v) => {
          const by = v.created_by_agent_id ? byId.get(v.created_by_agent_id) : undefined;
          return (
            <li key={v.id}>
              <button
                type="button"
                aria-current={v.version_number === viewing}
                aria-label={`Version ${v.version_number}${v.version_number === current ? ", current" : ""}, by ${by ? `@${by.handle}` : "you"}`}
                onClick={() => onPick(v.version_number)}
                className="w-full rounded-md border border-border p-2 text-left text-sm hover:bg-muted aria-[current=true]:border-primary"
              >
                <span className="font-medium">Version {v.version_number}</span>
                {v.version_number === current && <span className="text-muted-foreground"> · current</span>}
                <span className="block text-xs text-muted-foreground">
                  {by ? `@${by.handle}` : "You"} · {formatTime(v.created_at)}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
    </aside>
  );
}
