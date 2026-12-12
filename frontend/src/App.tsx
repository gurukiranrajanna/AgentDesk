import { QueryClientProvider, type QueryClient } from "@tanstack/react-query";
import { createBrowserRouter, createMemoryRouter, RouterProvider, type RouteObject } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { ProjectPage } from "@/pages/ProjectPage";

export const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <ProjectPage /> },
      { path: "/projects/:projectId", element: <ProjectPage /> },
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
