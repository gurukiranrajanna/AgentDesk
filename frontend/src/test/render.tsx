import { render } from "@testing-library/react";
import { QueryClient } from "@tanstack/react-query";
import { App } from "@/App";

export function renderApp(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...render(<App client={client} initialPath={path} />) };
}
