import { Link, Outlet } from "react-router-dom";

/** The frame around every signed-in page: a top bar and the page below it. */
export function AppShell({ actions }: { actions?: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-border px-4">
        <Link to="/" className="font-semibold tracking-tight">
          AgentDesk
        </Link>
        <nav className="flex items-center gap-2">{actions}</nav>
      </header>
      <main className="min-h-0 flex-1">
        <Outlet />
      </main>
    </div>
  );
}
