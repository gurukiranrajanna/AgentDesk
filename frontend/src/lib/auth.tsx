import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, onSignedOut } from "./api";
import type { AuthStatus } from "./types";

export const authKey = ["auth", "status"] as const;

/**
 * After signing in or out: drop every cached answer, since they belonged to the old session, and record the new
 * state. Whether sign-up is open doesn't change with the session, so it is kept.
 */
export function resetSession(client: QueryClient, signedIn: boolean) {
  const signup = client.getQueryData<AuthStatus>(authKey)?.signup;
  client.clear();
  client.setQueryData<AuthStatus>(authKey, { setup_needed: false, signed_in: signedIn, signup });
}

export function useAuthStatus() {
  return useQuery({ queryKey: authKey, queryFn: api.auth.status, staleTime: 60_000 });
}

/** Pages under this need the owner signed in; anyone else goes to /login and comes back after. */
export function RequireOwner() {
  const status = useAuthStatus();
  const location = useLocation();
  const navigate = useNavigate();
  const client = useQueryClient();

  useEffect(
    () =>
      onSignedOut(() => {
        resetSession(client, false);
        navigate("/login", { replace: true, state: { from: location.pathname } });
      }),
    [client, navigate, location.pathname],
  );

  if (status.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (status.isError || !status.data.signed_in) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <Outlet />;
}
