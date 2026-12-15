import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { useMessageStream } from "./stream";

export type ProjectStream = ReturnType<typeof useMessageStream>;

/**
 * The replies streaming in for the open project. The project page owns it, so the sidebar can show who is
 * working and a reply keeps streaming while you look at the board.
 */
export const ProjectStreamContext = createContext<ProjectStream | null>(null);

export function useProjectStream(): ProjectStream {
  const stream = useContext(ProjectStreamContext);
  if (!stream) throw new Error("useProjectStream needs a project page around it.");
  return stream;
}

export const projectApprovalsKey = (pid: number) => ["project", pid, "approvals"] as const;

/** Every approval in one project, newest first as the API returns them. */
export function useProjectApprovals(pid: number) {
  return useQuery({ queryKey: projectApprovalsKey(pid), queryFn: () => api.approvals.list(pid) });
}
