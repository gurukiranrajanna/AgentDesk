import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import type { DirectoryAgent, Summon, SummonFilters, SummonOutcome } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, EmptyState, ErrorNote } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/input";
import { cn } from "@/lib/utils";

function when(iso: string, timeZone: string) {
  return new Date(iso.endsWith("Z") ? iso : `${iso}Z`).toLocaleString(undefined, {
    timeZone,
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** Who asked: the agent that handed off and the person behind it, or just the person. */
function asker(s: Summon) {
  const person = s.by_user ?? "Someone";
  return s.by_agent ? `${s.by_agent} (for ${person})` : person;
}

function grouped(agents: DirectoryAgent[]) {
  const byProject = new Map<string, DirectoryAgent[]>();
  for (const a of agents) byProject.set(a.project_name, [...(byProject.get(a.project_name) ?? []), a]);
  return [...byProject.entries()];
}

/** The workspace's summon log: who summoned which agent, from which project into which, and when (AD-111). */
export function AuditPage() {
  const [filters, setFilters] = useState<SummonFilters>({});
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects.list });
  const agents = useQuery({ queryKey: ["directory", "agents"], queryFn: () => api.directory.agents() });
  const backwards = !!filters.from && !!filters.to && filters.from > filters.to;
  const log = useInfiniteQuery({
    queryKey: ["audit", "summons", filters],
    enabled: !backwards,
    queryFn: ({ pageParam }) => api.audit.summons({ ...filters }, pageParam),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before_id,
  });

  const set = <K extends keyof SummonFilters>(key: K, value: SummonFilters[K] | "") =>
    setFilters((f) => {
      const next = { ...f };
      if (value === "" || value === undefined) delete next[key];
      else next[key] = value as SummonFilters[K];
      return next;
    });
  const rows = log.data?.pages.flatMap((p) => p.items) ?? [];
  const timeZone = log.data?.pages[0]?.timezone ?? "UTC";
  const filtered = Object.keys(filters).length > 0;

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">Audit log</h1>
        <p className="text-sm text-muted-foreground">
          Every time an agent is summoned from another project, run or refused. Times are in {timeZone}.
        </p>
      </div>

      <Card className="grid gap-3 sm:grid-cols-5" role="search" aria-label="Filter the audit log">
        <Field id="audit-project" label="Project">
          {(p) => (
            <Select {...p} value={filters.project_id ?? ""} onChange={(e) => set("project_id", e.target.value ? Number(e.target.value) : "")}>
              <option value="">All projects</option>
              {projects.data?.map((pr) => (
                <option key={pr.id} value={pr.id}>
                  {pr.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field id="audit-agent" label="Agent">
          {(p) => (
            <Select {...p} value={filters.agent_id ?? ""} onChange={(e) => set("agent_id", e.target.value ? Number(e.target.value) : "")}>
              <option value="">All agents</option>
              {grouped(agents.data ?? []).map(([project, list]) => (
                <optgroup key={project} label={project}>
                  {list.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.mention}
                    </option>
                  ))}
                </optgroup>
              ))}
            </Select>
          )}
        </Field>
        <Field id="audit-outcome" label="Outcome">
          {(p) => (
            <Select {...p} value={filters.outcome ?? ""} onChange={(e) => set("outcome", e.target.value as SummonOutcome | "")}>
              <option value="">Ran or refused</option>
              <option value="ran">Ran</option>
              <option value="refused">Refused</option>
            </Select>
          )}
        </Field>
        <Field id="audit-from" label="From">
          {(p) => <Input {...p} type="date" value={filters.from ?? ""} onChange={(e) => set("from", e.target.value)} />}
        </Field>
        <Field id="audit-to" label="To" error={backwards ? "Pick a day on or after the From day." : undefined}>
          {(p) => <Input {...p} type="date" value={filters.to ?? ""} onChange={(e) => set("to", e.target.value)} />}
        </Field>
        {filtered && (
          <div className="sm:col-span-5">
            <Button variant="ghost" size="sm" onClick={() => setFilters({})}>
              Clear filters
            </Button>
          </div>
        )}
      </Card>

      {backwards ? null : log.isPending ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : log.isError ? (
        <ErrorNote error={log.error} />
      ) : rows.length === 0 ? (
        <EmptyState title={filtered ? "Nothing matches these filters" : "No summons yet"}>
          {filtered
            ? "Try a wider date range or another project."
            : "When someone mentions an agent from another project, like @legal/counsel, it shows up here."}
        </EmptyState>
      ) : (
        <ol className="space-y-2" aria-label="Summons">
          {rows.map((s) => (
            <SummonRow key={s.id} s={s} timeZone={timeZone} />
          ))}
        </ol>
      )}

      {log.hasNextPage && !backwards && (
        <Button variant="outline" onClick={() => log.fetchNextPage()} disabled={log.isFetchingNextPage}>
          {log.isFetchingNextPage ? "Loading…" : "Show older"}
        </Button>
      )}
    </div>
  );
}

function SummonRow({ s, timeZone }: { s: Summon; timeZone: string }) {
  const refused = s.outcome === "refused";
  return (
    <li>
      <Card className="space-y-1">
        <div className="flex items-start gap-2">
          <p className="text-sm">
            <span className="font-medium">{asker(s)}</span> summoned <span className="font-medium">{s.agent_mention}</span>{" "}
            <span className="text-muted-foreground">
              from {s.target_project_name} into {s.source_project_name}
            </span>
          </p>
          <Badge className={cn("ml-auto shrink-0", refused ? "bg-destructive/10 text-destructive" : "bg-success/10 text-success")}>
            {refused ? "Refused" : "Ran"}
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground">
          <time dateTime={s.created_at}>{when(s.created_at, timeZone)}</time>
        </p>
        {refused && s.reason && <p className="text-sm text-muted-foreground">{s.reason}</p>}
      </Card>
    </li>
  );
}
