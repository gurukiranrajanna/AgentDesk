import { Link, Outlet } from "react-router-dom";

/** The frame around every signed-in page: a slim rail on the left and the page beside it. On a phone the rail is a bar along the bottom (AD-64). */
export function AppShell({ actions }: { actions?: React.ReactNode }) {
  return (
    <div className="flex h-full flex-col-reverse md:flex-row">
      <nav
        aria-label="App"
        className="flex h-16 w-full shrink-0 flex-row items-center justify-around gap-1 overflow-x-auto border-t border-border bg-rail px-2 md:h-auto md:w-16 md:flex-col md:justify-start md:overflow-visible md:border-t-0 md:border-r md:px-0 md:py-4"
      >
        <Link
          to="/"
          aria-label="AgentDesk"
          title="Projects"
          className="flex shrink-0 flex-col items-center gap-1 rounded-[10px] p-1 text-foreground hover:bg-surface md:mb-4"
        >
          {/* The AgentDesk logo and name, the way Gemini shows its own (AD-153). The rail is narrow, so the name sits under the logo. */}
          <img src="/agentdesk-logo.png" alt="" width={32} height={32} className="size-8" />
          <span className="hidden text-[10px] font-semibold leading-none tracking-tight md:block">AgentDesk</span>
        </Link>
        {actions}
      </nav>
      <main className="min-h-0 min-w-0 flex-1 overflow-auto">
        <Outlet />
      </main>
    </div>
  );
}
