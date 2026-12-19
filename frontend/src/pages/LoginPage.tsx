import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { resetSession, useAuthStatus } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, ErrorNote } from "@/components/ui/card";
import { FieldError, Input, Label } from "@/components/ui/input";

/** Sign in, or create the one owner account the first time AgentDesk runs. */
export function LoginPage() {
  const status = useAuthStatus();
  const navigate = useNavigate();
  const location = useLocation();
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const setup = status.data?.setup_needed ?? false;
  const from = (location.state as { from?: string } | null)?.from;

  const submit = useMutation({
    mutationFn: () => (setup ? api.auth.setup(email, password) : api.auth.login(email, password)),
    onSuccess: async () => {
      resetSession(client, true);
      navigate(from && from !== "/login" ? from : "/", { replace: true });
    },
  });

  if (status.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (status.data?.signed_in) return <Navigate to="/" replace />;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit.mutate();
  };
  const error = submit.error instanceof ApiError ? submit.error : null;
  const passwordProblem = error?.fieldMessage("password");
  const emailProblem = error?.fieldMessage("email");

  return (
    <div className="flex min-h-full items-center justify-center bg-muted p-4">
      <Card className="w-full max-w-sm space-y-4 p-6">
        <div>
          <h1 className="text-xl font-semibold">AgentDesk</h1>
          <p className="text-sm text-muted-foreground">
            {setup ? "Create the owner account. You can invite your team once it's made." : "Sign in to your projects."}
          </p>
        </div>
        <form className="space-y-3" onSubmit={onSubmit} noValidate>
          <div className="space-y-1">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="username"
              required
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
              autoComplete={setup ? "new-password" : "current-password"}
              required
              value={password}
              aria-invalid={!!passwordProblem}
              aria-describedby={passwordProblem ? "password-error" : undefined}
              onChange={(e) => setPassword(e.target.value)}
            />
            {setup && <p className="text-xs text-muted-foreground">At least 10 characters.</p>}
            <FieldError id="password-error" message={passwordProblem} />
          </div>
          {submit.error && !emailProblem && !passwordProblem && <ErrorNote error={submit.error} />}
          <Button type="submit" className="w-full" disabled={submit.isPending || !email || !password}>
            {setup ? "Create account" : "Sign in"}
          </Button>
          {!setup && status.data?.signup === "open" && (
            <p className="text-center text-sm text-muted-foreground">
              New here?{" "}
              <Link to="/signup" className="font-medium text-foreground underline">
                Create an account
              </Link>
            </p>
          )}
        </form>
      </Card>
    </div>
  );
}
