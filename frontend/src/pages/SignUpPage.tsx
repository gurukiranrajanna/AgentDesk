import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { resetSession, useAuthStatus } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, ErrorNote } from "@/components/ui/card";
import { FieldError, Input, Label } from "@/components/ui/input";

/** The centred card the sign-in, sign-up and invite pages share. */
export function AuthCard({ subtitle, children }: { subtitle: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-h-full items-center justify-center bg-muted p-4">
      <Card className="w-full max-w-sm space-y-4 p-6">
        <div>
          <h1 className="text-xl font-semibold">AgentDesk</h1>
          <p className="text-sm text-muted-foreground">{subtitle}</p>
        </div>
        {children}
      </Card>
    </div>
  );
}

/**
 * Email and password for a new account (AD-109). With an invite token the email is the invite's and can't be
 * changed, and the new account joins that workspace; without one it gets a workspace of its own.
 */
export function SignUpForm({ inviteToken, fixedEmail, after }: { inviteToken?: string; fixedEmail?: string; after?: ReactNode }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [email, setEmail] = useState(fixedEmail ?? "");
  const [password, setPassword] = useState("");

  const submit = useMutation({
    mutationFn: () => api.auth.signup(email, password, inviteToken),
    onSuccess: () => {
      resetSession(client, true);
      navigate("/", { replace: true });
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit.mutate();
  };
  const error = submit.error instanceof ApiError ? submit.error : null;
  const passwordProblem = error?.fieldMessage("password");
  const emailProblem = error?.fieldMessage("email");

  return (
    <form className="space-y-3" onSubmit={onSubmit} noValidate>
      <div className="space-y-1">
        <Label htmlFor="email">Email</Label>
        <Input
          id="email"
          type="email"
          autoComplete="username"
          required
          readOnly={fixedEmail !== undefined}
          value={email}
          aria-invalid={!!emailProblem}
          aria-describedby={emailProblem ? "email-error" : undefined}
          onChange={(e) => setEmail(e.target.value)}
        />
        <FieldError id="email-error" message={emailProblem} />
      </div>
      <div className="space-y-1">
        <Label htmlFor="password">Password</Label>
        <Input
          id="password"
          type="password"
          autoComplete="new-password"
          required
          value={password}
          aria-invalid={!!passwordProblem}
          aria-describedby={passwordProblem ? "password-error" : undefined}
          onChange={(e) => setPassword(e.target.value)}
        />
        <p className="text-xs text-muted-foreground">At least 10 characters.</p>
        <FieldError id="password-error" message={passwordProblem} />
      </div>
      {submit.error && !emailProblem && !passwordProblem && <ErrorNote error={submit.error} />}
      <Button type="submit" className="w-full" disabled={submit.isPending || !email || !password}>
        Create account
      </Button>
      {after}
    </form>
  );
}

/** Make an account without an invite, when this AgentDesk lets anyone sign up (AD-109). */
export function SignUpPage() {
  const status = useAuthStatus();
  if (status.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (status.data?.signed_in) return <Navigate to="/" replace />;
  if (status.data?.setup_needed) return <Navigate to="/login" replace />;

  const signIn = (
    <p className="text-center text-sm text-muted-foreground">
      Already have an account?{" "}
      <Link to="/login" className="font-medium text-foreground underline">
        Sign in
      </Link>
    </p>
  );

  if (status.data?.signup !== "open") {
    return (
      <AuthCard subtitle="Accounts here are by invite.">
        <p className="text-sm">Ask someone in the workspace for an invite link, then open it to make your account.</p>
        {signIn}
      </AuthCard>
    );
  }
  return (
    <AuthCard subtitle="Make an account. You'll get a workspace of your own.">
      <SignUpForm after={signIn} />
    </AuthCard>
  );
}
