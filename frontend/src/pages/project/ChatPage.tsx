import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { Lock } from "lucide-react";
import { api } from "@/lib/api";
import { keys, useAgents, useDirectory, useProjectId } from "@/lib/hooks";
import { useProjectApprovals, useProjectStream } from "@/lib/live";
import { addMessage, messagesKey, type LiveRun } from "@/lib/stream";
import type { Agent, Approval, DirectoryAgent, Evaluation, Flow, Message, MessagePage } from "@/lib/types";
import { cn, formatTime } from "@/lib/utils";
import { AgentAvatar } from "@/components/AgentAvatar";
import { AgentBadge } from "@/components/AgentBadge";
import { ArtifactStateBadge } from "@/components/ArtifactStateBadge";
import { RunLog } from "@/components/RunLog";
import { FlowLauncher, useFlows } from "@/components/FlowLauncher";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorNote } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";

export { messagesKey };

/** The project's chat: every message, oldest at the top, a box to write the next one, and what's going on beside it (AD-7). */
export function ChatPage() {
  const pid = useProjectId();
  const agents = useAgents(pid);
  const approvals = useProjectApprovals(pid);
  const stream = useProjectStream();
  // AD-60: while set, what you send goes to that Slack thread too.
  const [slackThread, setSlackThread] = useState<number | null>(null);
  const pages = useInfiniteQuery({
    queryKey: messagesKey(pid),
    queryFn: ({ pageParam }) => api.messages.list(pid, pageParam),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  // Pages come newest first; the thread reads oldest first.
  const messages = useMemo(() => (pages.data?.pages.flatMap((p) => p.items) ?? []).slice().reverse(), [pages.data]);
  // AD-46: a reply from an agent summoned from another project names it @project/handle.
  const known = (id: number | null | undefined) => !id || (agents.data ?? []).some((a) => a.id === id);
  const strangers = agents.data !== undefined && (messages.some((m) => !known(m.agent_id)) || stream.live.some((r) => !known(r.agentId)));
  const directory = useDirectory(strangers);
  const byId = useMemo(() => {
    const map = new Map<number, Agent>();
    for (const a of directory.data ?? []) if (a.project_id !== pid) map.set(a.id, asVisitor(a));
    for (const a of agents.data ?? []) map.set(a.id, a);
    return map;
  }, [agents.data, directory.data, pid]);
  const approvalById = useMemo(() => new Map((approvals.data ?? []).map((a) => [a.id, a])), [approvals.data]);

  // A new "asks for your approval" message names an approval we haven't loaded yet: load it so its buttons show.
  const unknownApproval = approvals.isSuccess && messages.some((m) => m.approval_id && !approvalById.has(m.approval_id));
  const refetchApprovals = approvals.refetch;
  useEffect(() => {
    if (unknownApproval) void refetchApprovals();
  }, [unknownApproval, refetchApprovals]);

  const bottom = useRef<HTMLDivElement>(null);
  const lastId = messages.at(-1)?.id;
  const liveLength = stream.live.reduce((n, r) => n + r.text.length, 0);
  // Braces matter: current Chrome returns a Promise from scrollIntoView, and React would take it as the clean-up.
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [lastId, liveLength]);

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-auto px-3 py-5 sm:px-6" aria-live="polite">
          <div className="mx-auto max-w-3xl">
            {pages.hasNextPage && (
              <div className="mb-4 text-center">
                <Button variant="outline" size="sm" onClick={() => pages.fetchNextPage()} disabled={pages.isFetchingNextPage}>
                  Show older messages
                </Button>
              </div>
            )}
            <ErrorNote error={pages.error} />
            {pages.isSuccess && messages.length === 0 && (
              <EmptyState title="No messages yet">Write to an agent with @handle, for example “@pm plan the login page”.</EmptyState>
            )}
            <ol aria-label="Messages" className="flex flex-col gap-4">
              {messages.map((m) => (
                <MessageItem
                  key={m.id}
                  message={m}
                  agent={m.agent_id ? byId.get(m.agent_id) : undefined}
                  approval={m.approval_id ? approvalById.get(m.approval_id) : undefined}
                  agentsById={byId}
                  onReplyInSlack={m.slack_thread_id ? () => setSlackThread(m.slack_thread_id ?? null) : undefined}
                >
                  {m.sender_type === "user" && <MessageRuns pid={pid} messageId={m.id} agents={byId} />}
                </MessageItem>
              ))}
            </ol>
            {stream.live.length > 0 && (
              <ol aria-label="Replies in progress" className="mt-4 flex flex-col gap-4">
                {stream.live.map((r) => (
                  <LiveReply key={r.runId} run={r} agent={r.agentId ? byId.get(r.agentId) : undefined} onDismiss={() => stream.dismiss(r.runId)} />
                ))}
              </ol>
            )}
            <div ref={bottom} />
          </div>
        </div>
        <Composer
          pid={pid}
          agents={agents.data ?? []}
          onSent={stream.follow}
          slackThread={slackThread}
          onLeaveSlack={() => setSlackThread(null)}
        />
      </div>
      <ActivityPanel pid={pid} live={stream.live} agents={byId} approvals={approvals.data ?? []} />
    </div>
  );
}

const bodyText = "whitespace-pre-wrap break-words text-sm leading-relaxed";

/** AD-60: this message is part of a Slack thread. Replying here sends your message there too. */
function SlackMark({ onReply }: { onReply?: () => void }) {
  return (
    <span className="flex shrink-0 items-center gap-1.5 text-xs">
      <span className="rounded-full bg-muted px-2 py-0.5 font-medium text-muted-foreground">Slack</span>
      {onReply && (
        <button type="button" className="text-primary underline-offset-2 hover:underline" onClick={onReply}>
          Reply in Slack thread
        </button>
      )}
    </span>
  );
}

/** AD-160: what the project's reviewer agent made of a reply, shown under it. */
const VERDICT_TEXT: Record<Evaluation["verdict"], { label: (who: string) => string; tone: string }> = {
  pass: { label: (who) => `Checked by ${who}: looks right`, tone: "text-success" },
  concern: { label: (who) => `${who} has a concern`, tone: "text-warning" },
  unclear: { label: (who) => `${who} checked it but gave no clear verdict`, tone: "text-muted-foreground" },
  error: { label: (who) => `${who} couldn't check this reply`, tone: "text-muted-foreground" },
};

export function Verdict({ evaluation, agentsById }: { evaluation: Evaluation; agentsById?: Map<number, Agent> }) {
  const reviewer = evaluation.evaluator_agent_id ? agentsById?.get(evaluation.evaluator_agent_id) : undefined;
  const who = reviewer ? `@${reviewer.handle}` : "The reviewer";
  const text = VERDICT_TEXT[evaluation.verdict];
  return (
    <div role="note" aria-label="Review" className="mt-2 border-t border-border pt-2 text-xs">
      <p className={cn("font-medium", text.tone)}>{text.label(who)}</p>
      {evaluation.reasoning && <p className="mt-0.5 whitespace-pre-wrap text-muted-foreground">{evaluation.reasoning}</p>}
    </div>
  );
}

/** AD-161: why this step stopped for your approval instead of going ahead. */
export function ApprovalReason({ reason }: { reason: string }) {
  return (
    <p className="mt-1 text-xs text-muted-foreground">
      <span className="font-medium text-foreground/80">Why it asks: </span>
      {reason}
    </p>
  );
}

export function MessageItem({
  message,
  agent,
  approval,
  agentsById,
  onReplyInSlack,
  children,
}: {
  message: Message;
  agent?: Agent;
  approval?: Approval;
  agentsById?: Map<number, Agent>;
  onReplyInSlack?: () => void;
  children?: React.ReactNode;
}) {
  const time = (
    <>
      {message.slack_thread_id ? <SlackMark onReply={onReplyInSlack} /> : null}
      <time className="shrink-0 text-xs text-muted-foreground" dateTime={message.created_at}>
        {formatTime(message.created_at)}
      </time>
    </>
  );

  if (message.sender_type === "user") {
    return (
      <li aria-label={`Message ${message.id}`} className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md sm:max-w-[80%] bg-accent px-4 py-2.5">
        <p className={bodyText}>{message.content}</p>
        <div className="mt-1 flex items-center justify-end gap-2">
          <span className="text-xs font-medium text-foreground/70">You</span>
          {time}
        </div>
        {children}
      </li>
    );
  }

  // An agent asked for a go-ahead: show it as a card you can answer right here.
  if (message.approval_id) {
    return (
      <li aria-label={`Message ${message.id}`} className="flex gap-3 sm:mr-12">
        <span aria-hidden="true" className="flex size-8 shrink-0 items-center justify-center rounded-full bg-warning text-primary-foreground">
          <Lock className="size-4" />
        </span>
        <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-warning/40 bg-warning/10 px-4 py-3">
          <div className="mb-1 flex items-center gap-2">
            <span className="text-xs font-semibold text-warning">Needs your approval</span>
            <span className="ml-auto">{time}</span>
          </div>
          <p className={bodyText}>{message.content}</p>
          {approval?.reason && <ApprovalReason reason={approval.reason} />}
          {approval?.evaluation && <Verdict evaluation={approval.evaluation} agentsById={agentsById} />}
          {approval && <ApprovalDecision approval={approval} />}
          {children}
        </div>
      </li>
    );
  }

  const isAgent = message.sender_type === "agent";
  return (
    <li aria-label={`Message ${message.id}`} className="flex gap-3 sm:mr-12">
      {isAgent && agent ? (
        <AgentAvatar agent={agent} />
      ) : (
        <span aria-hidden="true" className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-[10px] font-bold text-muted-foreground">
          AD
        </span>
      )}
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-md border border-border bg-surface px-4 py-3">
        <div className="mb-1 flex items-center gap-2">
          {isAgent ? (
            agent ? (
              <AgentBadge agent={agent} />
            ) : (
              <span className="text-xs font-medium">A removed agent</span>
            )
          ) : (
            <span className="text-xs font-medium text-muted-foreground">AgentDesk</span>
          )}
          {agent && <span className="truncate text-xs text-muted-foreground">{agent.name}</span>}
          <span className="ml-auto">{time}</span>
        </div>
        <p className={bodyText}>{message.content}</p>
        {message.evaluation && <Verdict evaluation={message.evaluation} agentsById={agentsById} />}
        {children}
      </div>
    </li>
  );
}

/** Approve or reject where the agent asked, or show how it was decided. */
function ApprovalDecision({ approval }: { approval: Approval }) {
  const client = useQueryClient();
  const decide = useMutation({
    mutationFn: (yes: boolean) => (yes ? api.approvals.approve(approval.id) : api.approvals.reject(approval.id)),
    onSettled: () => {
      client.invalidateQueries({ queryKey: ["approvals"] });
      client.invalidateQueries({ queryKey: ["project", approval.project_id] });
    },
  });
  if (approval.status !== "pending") {
    return (
      <p className={cn("mt-2 text-xs font-medium", approval.status === "approved" ? "text-success" : "text-destructive")}>
        {approval.status === "approved" ? "Approved" : "Rejected"}
        {approval.decided_at && ` · ${formatTime(approval.decided_at)}`}
      </p>
    );
  }
  return (
    <div className="mt-3 space-y-2">
      <div className="flex gap-2">
        <Button
          size="sm"
          className="bg-warning text-primary-foreground hover:bg-warning/90"
          onClick={() => decide.mutate(true)}
          disabled={decide.isPending}
        >
          Approve
        </Button>
        <Button size="sm" variant="outline" onClick={() => decide.mutate(false)} disabled={decide.isPending}>
          Reject
        </Button>
      </div>
      <ErrorNote error={decide.error} />
    </div>
  );
}

/** The runs one message started, loaded when opened (AD-102). */
function MessageRuns({ pid, messageId, agents }: { pid: number; messageId: number; agents: Map<number, Agent> }) {
  const [open, setOpen] = useState(false);
  const runs = useQuery({
    queryKey: ["project", pid, "runs", { messageId }],
    queryFn: () => api.runs.list(pid, messageId),
    enabled: open,
  });
  return (
    <div className="mt-1 text-right">
      <button
        type="button"
        className="text-xs text-foreground/70 underline-offset-2 hover:underline"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? "Hide run log" : "Run log"}
      </button>
      {open && (
        <div className="mt-2 text-left">
          <ErrorNote error={runs.error} />
          {runs.isPending ? (
            <p className="text-xs text-muted-foreground">Loading…</p>
          ) : (
            runs.data && <RunLog runs={runs.data.slice().reverse()} agents={agents} />
          )}
        </div>
      )}
    </div>
  );
}

function LiveReply({ run, agent, onDismiss }: { run: LiveRun; agent?: Agent; onDismiss: () => void }) {
  const failed = run.status === "failed";
  return (
    <li aria-label={`Reply from @${run.handle}`} className="flex gap-3 sm:mr-12">
      {agent ? <AgentAvatar agent={agent} /> : <span aria-hidden="true" className="size-8 shrink-0 rounded-full bg-muted" />}
      <div
        className={cn(
          "min-w-0 flex-1 rounded-2xl rounded-tl-md border border-dashed px-4 py-3",
          failed ? "border-destructive/50" : "border-success/40",
        )}
      >
        <div className="mb-1 flex items-center gap-2">
          {agent ? <AgentBadge agent={agent} /> : <span className="text-xs font-medium">@{run.handle}</span>}
          <span className={cn("text-xs", failed ? "text-destructive" : "text-success")}>
            {failed ? "Couldn't finish" : run.text ? "Writing…" : "Thinking…"}
          </span>
          {failed && (
            <Button variant="ghost" size="sm" className="ml-auto" onClick={onDismiss}>
              Dismiss
            </Button>
          )}
        </div>
        {run.text && <p className={bodyText}>{run.text}</p>}
        {run.error && (
          <p role="alert" className="text-sm text-destructive">
            {run.error}
          </p>
        )}
      </div>
    </li>
  );
}

const panelHeading = "text-[11px] font-semibold uppercase tracking-wider text-muted-foreground";

/** What's running, what waits on you and what was made lately, beside the chat on wide screens. Errors stay quiet here. */
function ActivityPanel({
  pid,
  live,
  agents,
  approvals,
}: {
  pid: number;
  live: LiveRun[];
  agents: Map<number, Agent>;
  approvals: Approval[];
}) {
  const artifacts = useQuery({ queryKey: keys.artifacts(pid), queryFn: () => api.artifacts.list(pid) });
  const running = live.filter((r) => r.status !== "failed");
  const pending = approvals.filter((a) => a.status === "pending");
  const recent = (artifacts.data ?? [])
    .slice()
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, 4);
  const nameOf = (id: number | null, fallback: string) => (id ? agents.get(id)?.name : undefined) ?? fallback;

  return (
    <aside
      aria-label="Activity"
      className="hidden w-80 shrink-0 flex-col gap-6 overflow-auto border-l border-border bg-sidebar p-5 xl:flex"
    >
      <section aria-labelledby="activity-running" className="space-y-2">
        <h2 id="activity-running" className={panelHeading}>
          Running now
        </h2>
        {running.length === 0 && <p className="text-sm text-muted-foreground">Nothing is running.</p>}
        <ul className="space-y-2">
          {running.map((r) => (
            <li key={r.runId} className="rounded-[10px] border border-border bg-surface p-3 text-sm">
              <span className="font-medium">{nameOf(r.agentId, r.handle)}</span>
              <span className="mt-0.5 block text-xs text-success">
                {r.status === "queued" ? "Queued" : r.text ? "Writing a reply" : "Thinking"}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="activity-waiting" className="space-y-2">
        <div className="flex items-center">
          <h2 id="activity-waiting" className={cn(panelHeading, pending.length > 0 && "text-warning")}>
            Waiting for you{pending.length > 0 && ` · ${pending.length}`}
          </h2>
          {pending.length > 0 && (
            <Link to="/approvals" className="ml-auto text-xs text-primary hover:underline">
              See all
            </Link>
          )}
        </div>
        {pending.length === 0 && <p className="text-sm text-muted-foreground">Nothing needs you.</p>}
        <ul className="space-y-2">
          {pending.slice(0, 4).map((a) => (
            <li key={a.id} className="rounded-[10px] border border-warning/40 bg-warning/10 p-3 text-sm">
              <span className="block break-words">{a.description}</span>
              <span className="mt-0.5 block text-xs text-warning">Asked by {nameOf(a.requested_by_agent_id, "an agent")}</span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="activity-artifacts" className="space-y-2">
        <h2 id="activity-artifacts" className={panelHeading}>
          Recent artifacts
        </h2>
        {artifacts.isSuccess && recent.length === 0 && <p className="text-sm text-muted-foreground">No artifacts yet.</p>}
        <ul className="space-y-1">
          {recent.map((a) => (
            <li key={a.id} className="flex items-center gap-2 py-1 text-sm">
              <Link to={`/projects/${pid}/artifacts/${a.id}`} className="min-w-0 flex-1 truncate hover:underline">
                {a.title}
              </Link>
              <ArtifactStateBadge state={a.state} />
            </li>
          ))}
        </ul>
      </section>
    </aside>
  );
}

export interface MentionOption {
  key: string;
  insert: string;
  detail: string;
  colour?: string;
  project?: string; // another project's name, for an agent summoned from there (AD-46)
}

/** An agent from another project, shaped like one of ours so the chat can show its replies (AD-46). */
function asVisitor(a: DirectoryAgent): Agent {
  return { id: a.id, project_id: a.project_id, name: a.name, handle: a.mention.slice(1), colour: a.colour, system_prompt: "", created_at: "" };
}

/** The @word being typed just before the caret, if any. */
export function mentionAt(text: string, caret: number): { start: number; query: string } | null {
  const match = /(^|\s)@([\w:/-]*)$/.exec(text.slice(0, caret));
  if (!match) return null;
  return { start: caret - match[2].length - 1, query: match[2].toLowerCase() };
}

const MAX_OPTIONS = 8;

/**
 * Agents and switched-on flows whose handle starts with what's typed after the @, then agents from other
 * projects (AD-46) whose @project/handle, handle or project starts with it. This project's come first.
 */
export function mentionOptions(agents: Agent[], flows: Flow[], query: string, others: DirectoryAgent[] = []): MentionOption[] {
  const here: MentionOption[] = [
    ...agents.map((a) => ({ key: `agent-${a.id}`, insert: `@${a.handle}`, detail: a.name, colour: a.colour })),
    ...flows.filter((f) => f.enabled).map((f) => ({ key: `flow-${f.id}`, insert: f.handle, detail: f.name })),
  ].filter((o) => o.insert.slice(1).toLowerCase().startsWith(query));
  const ownIds = new Set(agents.map((a) => a.id));
  const elsewhere = others
    .filter((a) => !ownIds.has(a.id))
    .filter((a) => {
      const mention = a.mention.slice(1).toLowerCase();
      return mention.startsWith(query) || a.handle.toLowerCase().startsWith(query) || a.project_name.toLowerCase().startsWith(query);
    })
    .map((a) => ({ key: `agent-${a.id}`, insert: a.mention, detail: a.name, colour: a.colour, project: a.project_name }));
  return [...here, ...elsewhere].slice(0, MAX_OPTIONS);
}

function Composer({
  pid,
  agents,
  onSent,
  slackThread = null,
  onLeaveSlack,
}: {
  pid: number;
  agents: Agent[];
  onSent: (messageId: number) => void;
  slackThread?: number | null;
  onLeaveSlack?: () => void;
}) {
  const client = useQueryClient();
  const flows = useFlows(pid);
  const box = useRef<HTMLTextAreaElement>(null);
  const [text, setText] = useState("");
  const [caret, setCaret] = useState(0);
  const [active, setActive] = useState(0);
  const [dismissed, setDismissed] = useState(false);

  const mention = mentionAt(text, caret);
  const directory = useDirectory(mention !== null);
  const others = (directory.data ?? []).filter((a) => a.project_id !== pid);
  const options = mention ? mentionOptions(agents, flows.data ?? [], mention.query, others) : [];
  const open = !dismissed && options.length > 0;
  const current = open ? options[Math.min(active, options.length - 1)] : undefined;

  const send = useMutation({
    mutationFn: (content: string) => api.messages.send(pid, content, undefined, slackThread ?? undefined),
    onSuccess: (message, content) => {
      if (content === text.trim()) {
        setText("");
        setCaret(0);
      }
      // Show the new message at once, then follow the replies as they stream in.
      client.setQueryData<InfiniteData<MessagePage>>(messagesKey(pid), (data) => addMessage(data, message));
      onSent(message.id);
    },
  });
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const content = text.trim();
    if (content && !send.isPending) send.mutate(content);
  };
  const edit = (value: string, at: number) => {
    setText(value);
    setCaret(at);
    setActive(0);
    setDismissed(false);
  };
  const pick = (option: MentionOption) => {
    if (!mention) return;
    const before = text.slice(0, mention.start) + option.insert + " ";
    edit(before + text.slice(caret), before.length);
    requestAnimationFrame(() => {
      box.current?.focus();
      box.current?.setSelectionRange(before.length, before.length);
    });
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (current) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const step = e.key === "ArrowDown" ? 1 : -1;
        setActive((i) => (Math.min(i, options.length - 1) + step + options.length) % options.length);
        return;
      }
      if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
        e.preventDefault();
        pick(current);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setDismissed(true);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };
  const syncCaret = () => setCaret(box.current?.selectionStart ?? text.length);

  return (
    <div className="mx-auto w-full max-w-3xl space-y-2 px-3 pb-3 sm:px-6 sm:pb-5">
      <ErrorNote error={send.error} />
      <FlowLauncher pid={pid} busy={send.isPending} onStart={(content) => send.mutate(content)} />
      {slackThread !== null && (
        <div role="status" className="flex items-center gap-2 rounded-lg bg-muted px-3 py-1.5 text-xs">
          <span>Replying in the Slack thread. What you send goes to Slack too.</span>
          <button type="button" className="ml-auto text-primary underline-offset-2 hover:underline" onClick={onLeaveSlack}>
            Stop replying in Slack
          </button>
        </div>
      )}
      <form onSubmit={submit} className="relative rounded-2xl border border-border bg-surface p-3 focus-within:border-primary/60">
        {open && (
          <ul
            id="mention-options"
            role="listbox"
            aria-label="Mention an agent or flow"
            className="absolute bottom-full left-0 z-10 mb-2 w-80 max-w-full space-y-0.5 rounded-xl border border-border bg-surface p-1.5 shadow-xl shadow-black/40"
          >
            {options.map((o) => (
              <li
                key={o.key}
                id={`mention-${o.key}`}
                role="option"
                aria-selected={o === current}
                className={cn("flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm", o === current && "bg-muted")}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(o);
                }}
              >
                {o.colour ? (
                  <span aria-hidden="true" className="size-5 shrink-0 rounded-full" style={{ backgroundColor: o.colour }} />
                ) : (
                  <span
                    aria-hidden="true"
                    className="flex size-5 shrink-0 items-center justify-center rounded-md bg-muted text-[10px] text-primary"
                  >
                    ▶
                  </span>
                )}
                <span className={cn("shrink-0", !o.colour && "font-mono text-xs")}>{o.insert}</span>
                <span className="ml-auto truncate text-xs text-muted-foreground">
                  {o.detail}
                  {o.project && <span className="text-foreground/80"> · {o.project}</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
        <Textarea
          ref={box}
          aria-label="Message"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={open ? "mention-options" : undefined}
          aria-activedescendant={current ? `mention-${current.key}` : undefined}
          placeholder="Message an agent with @handle. Enter sends, Shift+Enter adds a line."
          rows={2}
          className="min-h-0 resize-none border-0 bg-transparent px-1 shadow-none focus-visible:ring-0 focus-visible:outline-none"
          maxLength={20000}
          value={text}
          onChange={(e) => edit(e.target.value, e.target.selectionStart ?? e.target.value.length)}
          onKeyDown={onKeyDown}
          onKeyUp={(e) => {
            if (e.key.startsWith("Arrow") && !open) syncCaret();
          }}
          onClick={syncCaret}
        />
        <div className="mt-2 flex items-center justify-end gap-3">
          <span className="text-xs text-muted-foreground">Type @ to mention an agent or flow</span>
          <Button type="submit" disabled={!text.trim() || send.isPending}>
            Send
          </Button>
        </div>
      </form>
    </div>
  );
}
