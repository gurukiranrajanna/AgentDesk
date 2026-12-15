import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "./api";

export const keys = {
  project: (pid: number) => ["project", pid] as const,
  agents: (pid: number) => ["project", pid, "agents"] as const,
  artifacts: (pid: number) => ["project", pid, "artifacts"] as const,
  artifact: (pid: number, id: number) => ["project", pid, "artifacts", id] as const,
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
