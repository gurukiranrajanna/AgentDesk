import { Link, Outlet } from "react-router-dom";

/** The frame around every signed-in page: a slim rail on the left and the page beside it. */
export function AppShell({ actions }: { actions?: React.ReactNode }) {
  return (
    <div className="flex h-full">
      <nav aria-label="App" className="flex w-16 shrink-0 flex-col items-center gap-1 border-r border-border bg-rail py-4">
        <Link
          to="/"
          aria-label="AgentDesk"
          title="Projects"
          className="mb-4 flex size-9 items-center justify-center rounded-[10px] bg-primary text-sm font-bold text-primary-foreground"
        >
          AD
        </Link>
        {actions}
      </nav>
      <main className="min-h-0 min-w-0 flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  );
}
