import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { resetSession, useAuthStatus } from "@/lib/auth";
import type { InviteStatus } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/card";
import { AuthCard, SignUpForm } from "@/pages/SignUpPage";

const notUsable: Record<Exclude<InviteStatus, "valid">, string> = {
  expired: "This invite has expired. Ask the person who invited you for a new one.",
  revoked: "This invite was cancelled. Ask the person who invited you for a new one.",
  accepted: "This invite has already been used. Sign in to open the workspace.",
};

/**
 * Where an invite link lands (AD-109). It says which workspace the invite is for, then either makes the
 * account (signed out) or adds the signed-in account to the workspace, and opens it.
 */
export function InvitePage() {
  const { token = "" } = useParams();
  const status = useAuthStatus();
  const navigate = useNavigate();
  const client = useQueryClient();
  const preview = useQuery({ queryKey: ["invite", token], queryFn: () => api.invites.preview(token), retry: false });

  const accept = useMutation({
    mutationFn: () => api.invites.accept(token),
    onSuccess: () => {
      // Switching workspace changes everything the cached queries returned.
      resetSession(client, true);
      navigate("/", { replace: true });
    },
  });

  if (status.isPending || preview.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;

  const signIn = (label: string) => (
    <Link to="/login" state={{ from: `/invite/${token}` }} className="font-medium text-foreground underline">
      {label}
    </Link>
  );

  if (preview.isError) {
    const missing = preview.error instanceof ApiError && preview.error.status === 404;
    return (
      <AuthCard subtitle="Invite">
        {missing ? (
          <p className="text-sm">This invite link doesn't work. Check that you copied all of it, or ask for a new one.</p>
        ) : (
          <ErrorNote error={preview.error} />
        )}
      </AuthCard>
    );
  }

  const invite = preview.data;
  const heading = (
    <>
      You're invited to <strong className="text-foreground">{invite.workspace_name}</strong> as {invite.role === "admin" ? "an admin" : "a member"}.
    </>
  );

  if (invite.status !== "valid") {
    return (
      <AuthCard subtitle={heading}>
        <p className="text-sm">{notUsable[invite.status]}</p>
        {invite.status === "accepted" && !status.data?.signed_in && <p className="text-sm">{signIn("Sign in")}</p>}
      </AuthCard>
    );
  }

  if (status.data?.signed_in) {
    return (
      <AuthCard subtitle={heading}>
        <p className="text-sm text-muted-foreground">The invite is for {invite.email}.</p>
        {accept.error && <ErrorNote error={accept.error} />}
        <Button className="w-full" onClick={() => accept.mutate()} disabled={accept.isPending}>
          Join {invite.workspace_name}
        </Button>
      </AuthCard>
    );
  }

  return (
    <AuthCard subtitle={heading}>
      <SignUpForm
        inviteToken={token}
        fixedEmail={invite.email}
        after={
          <p className="text-center text-sm text-muted-foreground">
            Already have an account? {signIn("Sign in to join")}
          </p>
        }
      />
    </AuthCard>
  );
}
