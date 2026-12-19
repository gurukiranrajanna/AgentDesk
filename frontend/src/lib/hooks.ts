import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "./api";

export const keys = {
  project: (pid: number) => ["project", pid] as const,
  agents: (pid: number) => ["project", pid, "agents"] as const,
  artifacts: (pid: number) => ["project", pid, "artifacts"] as const,
  artifact: (pid: number, id: number) => ["project", pid, "artifacts", id] as const,
  workflows: (pid: number) => ["project", pid, "workflows"] as const,
  workflow: (pid: number, id: number) => ["project", pid, "workflows", id] as const,
  workflowRuns: (pid: number) => ["project", pid, "workflow-runs"] as const,
  workflowRun: (pid: number, id: number) => ["project", pid, "workflow-runs", id] as const,
  workflowRunList: (pid: number, workflowId: number) => ["project", pid, "workflow-runs", { workflowId }] as const,
};

export function useProjectId(): number {
  const { projectId } = useParams();
  return Number(projectId);
}

export function useProject(pid: number) {
  return useQuery({ queryKey: keys.project(pid), queryFn: () => api.projects.get(pid) });
}

export function useAgents(pid: number) {
  return useQuery({ queryKey: keys.agents(pid), queryFn: () => api.agents.list(pid) });
}

/** Agents in every project of the workspace, for @ mentions across projects (AD-46). Loaded only when needed. */
export function useDirectory(enabled: boolean) {
  return useQuery({
    queryKey: ["directory", "agents"],
    queryFn: () => api.directory.agents(),
    enabled,
    staleTime: 60_000,
  });
}
