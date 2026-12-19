import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, useNavigate } from "react-router-dom";
import { Inbox, LogOut, ScrollText, Settings, Users } from "lucide-react";
import { api } from "@/lib/api";
import { resetSession } from "@/lib/auth";
import { cn } from "@/lib/utils";

const item =
  "flex w-12 shrink-0 flex-col items-center gap-1 rounded-[10px] py-2 text-[11px] text-muted-foreground hover:bg-muted hover:text-foreground";
const active = "bg-muted text-foreground";

export function SignOutButton() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const signOut = useMutation({
    mutationFn: api.auth.logout,
    onSettled: () => {
      resetSession(client, false);
      navigate("/login", { replace: true });
    },
  });
  return (
    <button type="button" className={cn(item, "cursor-pointer")} onClick={() => signOut.mutate()} disabled={signOut.isPending}>
      <LogOut className="size-5" aria-hidden="true" />
      Sign out
    </button>
  );
}

/** Approvals waiting across every project, for the badge on the rail. */
function useWaitingCount() {
  const pending = useQuery({ queryKey: ["approvals", "pending"], queryFn: () => api.approvals.all("pending") });
  return pending.data?.filter((a) => a.status === "pending").length ?? 0;
}

/** The rail's links: approvals with how many wait for you, settings, and signing out. */
export function TopNav() {
  const waiting = useWaitingCount();
  return (
    <>
      <NavLink to="/approvals" className={({ isActive }) => cn(item, "relative", isActive && active)}>
        <Inbox className="size-5" aria-hidden="true" />
        Approvals
        {waiting > 0 && (
          <span className="absolute top-1 right-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-1 text-[10px] font-bold text-primary-foreground">
            {waiting}
            <span className="sr-only"> waiting</span>
          </span>
        )}
      </NavLink>
      <NavLink to="/workspace" className={({ isActive }) => cn(item, isActive && active)}>
        <Users className="size-5" aria-hidden="true" />
        Team
      </NavLink>
      <NavLink to="/audit" className={({ isActive }) => cn(item, isActive && active)}>
        <ScrollText className="size-5" aria-hidden="true" />
        Audit log
      </NavLink>
      <div className="flex flex-row items-center gap-1 md:mt-auto md:flex-col">
        <NavLink to="/settings" className={({ isActive }) => cn(item, isActive && active)}>
          <Settings className="size-5" aria-hidden="true" />
          Settings
        </NavLink>
        <SignOutButton />
      </div>
    </>
  );
}
