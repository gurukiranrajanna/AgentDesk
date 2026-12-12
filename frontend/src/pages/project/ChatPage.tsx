import { useInfiniteQuery, useMutation, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api } from "@/lib/api";
import { useAgents, useProjectId } from "@/lib/hooks";
import type { Agent, Message, MessagePage } from "@/lib/types";
import { formatTime } from "@/lib/utils";
import { AgentBadge } from "@/components/AgentBadge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorNote } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";

export const messagesKey = (pid: number) => ["project", pid, "messages"] as const;

/** The project's chat: every message, oldest at the top, and a box to write the next one (AD-7). */
export function ChatPage() {
  const pid = useProjectId();
  const agents = useAgents(pid);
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
  useEffect(() => bottom.current?.scrollIntoView?.({ block: "end" }), [lastId]);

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
            <MessageItem key={m.id} message={m} agent={m.agent_id ? byId.get(m.agent_id) : undefined} />
          ))}
        </ol>
        <div ref={bottom} />
      </div>
      <Composer pid={pid} />
    </div>
  );
}

export function MessageItem({ message, agent }: { message: Message; agent?: Agent }) {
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
    </li>
  );
}

function Composer({ pid }: { pid: number }) {
  const client = useQueryClient();
  const [text, setText] = useState("");
  const send = useMutation({
    mutationFn: (content: string) => api.messages.send(pid, content),
    onSuccess: (message) => {
      setText("");
      // Put the new message at the newest end at once; replies arrive with the next refresh.
      client.setQueryData<InfiniteData<MessagePage>>(messagesKey(pid), (data) =>
        data
          ? { ...data, pages: [{ ...data.pages[0], items: [message, ...data.pages[0].items] }, ...data.pages.slice(1)] }
          : data,
      );
      client.invalidateQueries({ queryKey: messagesKey(pid) });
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
    <form onSubmit={submit} className="space-y-2 border-t border-border p-3">
      <ErrorNote error={send.error} />
      <div className="flex items-end gap-2">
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
      </div>
    </form>
  );
}
