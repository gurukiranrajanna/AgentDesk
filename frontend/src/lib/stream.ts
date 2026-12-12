import { useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Message, MessagePage } from "./types";

/** An agent or flow run that is still writing its reply. */
export interface LiveRun {
  runId: number;
  agentId: number | null;
  handle: string;
  text: string;
  status: "running" | "failed" | "queued";
  error: string;
}

export const messagesKey = (pid: number) => ["project", pid, "messages"] as const;

/** Add a message to the cached thread unless it's there already. */
export function addMessage(data: InfiniteData<MessagePage> | undefined, m: Message) {
  if (!data || data.pages.some((p) => p.items.some((x) => x.id === m.id))) return data;
  const [first, ...rest] = data.pages;
  return { ...data, pages: [{ ...first, items: [m, ...first.items] }, ...rest] };
}

/**
 * Follow the server-sent events for one sent message (AD-101): show each reply as its tokens arrive,
 * swap in the saved message when it lands, and refresh everything the turn may have changed when done.
 */
export function useMessageStream(pid: number) {
  const client = useQueryClient();
  const [live, setLive] = useState<LiveRun[]>([]);
  const sources = useRef(new Set<EventSource>());

  useEffect(() => {
    const open = sources.current;
    return () => open.forEach((s) => s.close());
  }, []);

  const follow = useCallback(
    (messageId: number) => {
      const source = new EventSource(api.messages.streamUrl(pid, messageId));
      sources.current.add(source);
      const data = (e: Event) => JSON.parse((e as MessageEvent).data || "{}");
      const update = (runId: number, change: (r: LiveRun) => LiveRun | null) =>
        setLive((runs) => runs.flatMap((r) => (r.runId === runId ? (change(r) ?? []) : [r])));

      source.addEventListener("run", (e) => {
        const d = data(e);
        setLive((runs) => [
          ...runs.filter((r) => r.runId !== d.run_id),
          { runId: d.run_id, agentId: d.agent_id, handle: d.handle, text: "", status: "running", error: "" },
        ]);
      });
      source.addEventListener("token", (e) => {
        const d = data(e);
        update(d.run_id, (r) => ({ ...r, text: r.text + d.text }));
      });
      source.addEventListener("message", (e) => {
        const m = data(e) as Message;
        client.setQueryData<InfiniteData<MessagePage>>(messagesKey(pid), (cached) => addMessage(cached, m));
      });
      source.addEventListener("run_done", (e) => {
        const d = data(e);
        // A finished reply is now a saved message, so its live bubble goes. Failures stay visible.
        update(d.run_id, (r) => (d.status === "failed" ? { ...r, status: "failed", error: d.error } : null));
      });
      const finish = () => {
        source.close();
        sources.current.delete(source);
        setLive((runs) => runs.filter((r) => r.status === "failed"));
        client.invalidateQueries({ queryKey: ["project", pid] });
      };
      source.addEventListener("done", finish);
      source.onerror = () => {
        // The browser would reconnect and replay; the saved thread is the truth, so stop and reload it.
        if (source.readyState !== EventSource.CLOSED) finish();
      };
    },
    [client, pid],
  );

  const dismiss = useCallback((runId: number) => setLive((runs) => runs.filter((r) => r.runId !== runId)), []);

  return { live, follow, dismiss };
}
