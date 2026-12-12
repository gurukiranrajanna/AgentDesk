import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { authKey } from "@/lib/auth";
import { Button } from "@/components/ui/button";

export function SignOutButton() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const signOut = useMutation({
    mutationFn: api.auth.logout,
    onSettled: () => {
      client.clear();
      client.setQueryData(authKey, { setup_needed: false, signed_in: false });
      navigate("/login", { replace: true });
    },
  });
  return (
    <Button variant="ghost" size="sm" onClick={() => signOut.mutate()} disabled={signOut.isPending}>
      Sign out
    </Button>
  );
}

export function TopNav() {
  return (
    <>
      <Link to="/approvals" className="rounded-md px-3 py-1.5 text-sm hover:bg-muted">
        Approvals
      </Link>
      <Link to="/settings" className="rounded-md px-3 py-1.5 text-sm hover:bg-muted">
        Settings
      </Link>
      <SignOutButton />
    </>
  );
}
