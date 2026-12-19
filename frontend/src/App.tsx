import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { createBrowserRouter, createMemoryRouter, RouterProvider, type RouteObject } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { TopNav } from "@/components/AccountMenu";
import { RequireOwner } from "@/lib/auth";
import { LoginPage } from "@/pages/LoginPage";
import { SignUpPage } from "@/pages/SignUpPage";
import { InvitePage } from "@/pages/InvitePage";
import { ProjectPage } from "@/pages/ProjectPage";
import { ChatPage } from "@/pages/project/ChatPage";
import { AgentsPage } from "@/pages/project/AgentsPage";
import { ArtifactsPage } from "@/pages/project/ArtifactsPage";
import { BoardPage } from "@/pages/project/BoardPage";
import { TaskPage } from "@/pages/project/TaskPage";
import { ArtifactPage } from "@/pages/project/ArtifactPage";
import { WorkflowsPage } from "@/pages/project/WorkflowsPage";
import { WorkflowRunsPage } from "@/pages/project/WorkflowRunsPage";
import { WorkflowBuilderPage } from "@/pages/project/WorkflowBuilderPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { ConnectionsPage } from "@/pages/ConnectionsPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { ApprovalsPage } from "@/pages/ApprovalsPage";
import { AuditPage } from "@/pages/AuditPage";
import { WorkspacePage } from "@/pages/WorkspacePage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignUpPage /> },
  { path: "/invite/:token", element: <InvitePage /> },
  {
    element: <RequireOwner />,
    children: [
      {
        element: <AppShell actions={<TopNav />} />,
        children: [
          { path: "/", element: <ProjectsPage /> },
          { path: "/settings", element: <SettingsPage /> },
          { path: "/settings/connections", element: <ConnectionsPage /> },
          { path: "/approvals", element: <ApprovalsPage /> },
          { path: "/workspace", element: <WorkspacePage /> },
          { path: "/audit", element: <AuditPage /> },
          {
            path: "/projects/:projectId",
            element: <ProjectPage />,
            children: [
              { index: true, element: <ChatPage /> },
              { path: "board", element: <BoardPage /> },
              { path: "tasks/:taskId", element: <TaskPage /> },
              { path: "artifacts", element: <ArtifactsPage /> },
              { path: "artifacts/:artifactId", element: <ArtifactPage /> },
              { path: "agents", element: <AgentsPage /> },
              { path: "workflows", element: <WorkflowsPage /> },
              { path: "workflows/:workflowId", element: <WorkflowBuilderPage /> },
              { path: "workflows/:workflowId/runs", element: <WorkflowRunsPage /> },
            ],
          },
        ],
      },
    ],
  },
];

export function App({ client, initialPath }: { client: QueryClient; initialPath?: string }) {
  const router = initialPath ? createMemoryRouter(routes, { initialEntries: [initialPath] }) : createBrowserRouter(routes);
  return (
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
