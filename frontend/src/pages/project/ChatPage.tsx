import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api } from "@/lib/api";
import { useAgents, useProjectId } from "@/lib/hooks";
import { addMessage, messagesKey, useMessageStream, type LiveRun } from "@/lib/stream";
import type { Agent, Message, MessagePage } from "@/lib/types";
import { formatTime } from "@/lib/utils";
import { AgentBadge } from "@/components/AgentBadge";
import { RunLog } from "@/components/RunLog";
import { FlowLauncher } from "@/components/FlowLauncher";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorNote } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";

export { messagesKey };

/** The project's chat: every message, oldest at the top, and a box to write the next one (AD-7). */
export function ChatPage() {
  const pid = useProjectId();
  const agents = useAgents(pid);
  const stream = useMessageStream(pid);
  const pages = useInfiniteQuery({
    queryKey: messagesKey(pid),
    queryFn: ({ pageParam }) => api.messages.list(pid, pageParam),
    initialPageParam: undefined as number | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  // Pages come newest first; the thread reads oldest first.
  const messages = useMemo(() => (pages.data?.pages.flatMap((p) => p.items) ?? []).slice().reverse(), [pages.data]);
  const byId = useMemo(() => new Map((agents.data ?? []).map((a) => [a.id, a])), [agents.data]);

  const bottom = useRef<HTMLDivElement>(null);
  const lastId = messages.at(-1)?.id;
  const liveLength = stream.live.reduce((n, r) => n + r.text.length, 0);
  // Braces matter: current Chrome returns a Promise from scrollIntoView, and React would take it as the clean-up.
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [lastId, liveLength]);

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-auto p-4" aria-live="polite">
        {pages.hasNextPage && (
          <div className="mb-3 text-center">
            <Button variant="outline" size="sm" onClick={() => pages.fetchNextPage()} disabled={pages.isFetchingNextPage}>
              Show older messages
            </Button>
          </div>
        )}
        <ErrorNote error={pages.error} />
        {pages.isSuccess && messages.length === 0 && (
          <EmptyState title="No messages yet">Write to an agent with @handle, for example “@pm plan the login page”.</EmptyState>
        )}
        <ol aria-label="Messages" className="space-y-3">
          {messages.map((m) => (
            <MessageItem key={m.id} message={m} agent={m.agent_id ? byId.get(m.agent_id) : undefined}>
              {m.sender_type === "user" && <MessageRuns pid={pid} messageId={m.id} agents={byId} />}
            </MessageItem>
          ))}
        </ol>
        {stream.live.length > 0 && (
          <ol aria-label="Replies in progress" className="mt-3 space-y-3">
            {stream.live.map((r) => (
              <LiveReply key={r.runId} run={r} agent={r.agentId ? byId.get(r.agentId) : undefined} onDismiss={() => stream.dismiss(r.runId)} />
            ))}
          </ol>
        )}
        <div ref={bottom} />
      </div>
      <Composer pid={pid} onSent={stream.follow} />
    </div>
  );
}

export function MessageItem({ message, agent, children }: { message: Message; agent?: Agent; children?: React.ReactNode }) {
  const who =
    message.sender_type === "user" ? (
      <span className="text-xs font-medium">You</span>
    ) : message.sender_type === "agent" ? (
      agent ? <AgentBadge agent={agent} /> : <span className="text-xs font-medium">A removed agent</span>
    ) : (
      <span className="text-xs font-medium text-muted-foreground">AgentDesk</span>
    );
  return (
    <li
      aria-label={`Message ${message.id}`}
      className={message.sender_type === "user" ? "ml-12 rounded-md bg-accent p-3" : "mr-12 rounded-md border border-border p-3"}
      style={message.sender_type === "agent" && agent ? { borderLeft: `4px solid ${agent.colour}` } : undefined}
    >
      <div className="mb-1 flex items-center gap-2">
        {who}
        {agent && <span className="text-xs text-muted-foreground">{agent.name}</span>}
        <time className="ml-auto text-xs text-muted-foreground" dateTime={message.created_at}>
          {formatTime(message.created_at)}
        </time>
      </div>
      <p className="whitespace-pre-wrap break-words text-sm">{message.content}</p>
      {children}
    </li>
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
    <div className="mt-2">
      <button
        type="button"
        className="text-xs text-muted-foreground underline-offset-2 hover:underline"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? "Hide run log" : "Run log"}
      </button>
      {open && (
        <div className="mt-2">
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
  return (
    <li aria-label={`Reply from @${run.handle}`} className="mr-12 rounded-md border border-dashed border-border p-3">
      <div className="mb-1 flex items-center gap-2">
        {agent ? <AgentBadge agent={agent} /> : <span className="text-xs font-medium">@{run.handle}</span>}
        <span className="text-xs text-muted-foreground">
          {run.status === "failed" ? "Couldn't finish" : run.text ? "Writing…" : "Thinking…"}
        </span>
        {run.status === "failed" && (
          <Button variant="ghost" size="sm" className="ml-auto" onClick={onDismiss}>
            Dismiss
          </Button>
        )}
      </div>
      {run.text && <p className="whitespace-pre-wrap break-words text-sm">{run.text}</p>}
      {run.error && (
        <p role="alert" className="text-sm text-destructive">
          {run.error}
        </p>
      )}
    </li>
  );
}

function Composer({ pid, onSent }: { pid: number; onSent: (messageId: number) => void }) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: (content: string) => api.messages.send(pid, content),
    onSuccess: (message, content) => {
      if (content === text.trim()) setText("");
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
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };
  return (
    <div className="space-y-2 border-t border-border p-3">
      <ErrorNote error={send.error} />
      <FlowLauncher pid={pid} busy={send.isPending} onStart={(content) => send.mutate(content)} />
      <form onSubmit={submit} className="flex items-end gap-2">
        <Textarea
          aria-label="Message"
          placeholder="Message an agent with @handle. Enter sends, Shift+Enter adds a line."
          rows={2}
          className="min-h-0 resize-none"
          maxLength={20000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <Button type="submit" disabled={!text.trim() || send.isPending}>
          Send
        </Button>
      </form>
    </div>
  );
}
