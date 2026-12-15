import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, onSignedOut } from "./api";

export const authKey = ["auth", "status"] as const;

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
        client.clear();
        client.setQueryData(authKey, { setup_needed: false, signed_in: false });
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
