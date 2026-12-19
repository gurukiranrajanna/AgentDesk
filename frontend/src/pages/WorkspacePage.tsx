import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import type { CurrentWorkspace, Invite, InviteCreated, InviteRole, Member, WorkspaceRole } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Badge, Card, ErrorNote } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/input";

const workspaceKey = ["workspace"];
const invitesKey = ["workspace", "invites"];

const roleName: Record<WorkspaceRole, string> = { owner: "Owner", admin: "Admin", member: "Member" };
const statusName: Record<Invite["status"], string> = {
  valid: "Pending",
  expired: "Expired",
  accepted: "Accepted",
  revoked: "Revoked",
};

function day(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** The workspace's members and invites (AD-110). Owners and admins invite and remove people; owners change roles. */
export function WorkspacePage() {
  const workspace = useQuery({ queryKey: workspaceKey, queryFn: api.workspace.current });
  const me = useQuery({ queryKey: ["auth", "me"], queryFn: api.auth.me });

  if (workspace.isPending) return <p className="p-6 text-sm text-muted-foreground">Loading…</p>;
  if (workspace.isError) {
    return (
      <div className="p-6">
        <ErrorNote error={workspace.error} />
      </div>
    );
  }
  const ws = workspace.data;
  const manage = ws.permissions.includes("manage_workspace");

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-6">
      <WorkspaceName ws={ws} canRename={manage} />
      <MembersSection ws={ws} myId={me.data?.id} />
      {manage && <InvitesSection />}
    </div>
  );
}

function WorkspaceName({ ws, canRename }: { ws: CurrentWorkspace; canRename: boolean }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(ws.name);
  const rename = useMutation({
    mutationFn: () => api.workspace.rename(name.trim()),
    onSuccess: (data) => {
      client.setQueryData(workspaceKey, data);
      setEditing(false);
    },
  });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) rename.mutate();
  };

  if (editing) {
    return (
      <form onSubmit={onSubmit} className="space-y-2">
        <Field id="workspace-name" label="Workspace name">
          {(p) => (
            <div className="flex gap-2">
              <Input {...p} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
              <Button type="submit" disabled={!name.trim() || rename.isPending}>
                Save
              </Button>
              <Button variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          )}
        </Field>
        <ErrorNote error={rename.error} />
      </form>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <h1 className="text-2xl font-semibold">{ws.name}</h1>
      <Badge>Your role: {roleName[ws.role]}</Badge>
      {canRename && (
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setName(ws.name);
            setEditing(true);
          }}
        >
          Rename
        </Button>
      )}
    </div>
  );
}

function MembersSection({ ws, myId }: { ws: CurrentWorkspace; myId?: number }) {
  return (
    <Card className="space-y-4">
      <div>
        <h2 className="font-semibold">Members</h2>
        <p className="text-sm text-muted-foreground">
          Owners can change roles. Owners and admins can invite and remove people. Everyone can use the projects here.
        </p>
      </div>
      <ul className="space-y-2">
        {ws.members.map((m) => (
          <MemberRow key={m.user_id} member={m} ws={ws} isMe={m.user_id === myId} />
        ))}
      </ul>
    </Card>
  );
}

function MemberRow({ member, ws, isMe }: { member: Member; ws: CurrentWorkspace; isMe: boolean }) {
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const canChangeRoles = ws.permissions.includes("change_roles");
  const canRemove = !isMe && (member.role === "owner" ? canChangeRoles : ws.permissions.includes("manage_workspace"));
  const setRole = useMutation({
    mutationFn: (role: WorkspaceRole) => api.workspace.setRole(member.user_id, role),
    onSuccess: (data) => client.setQueryData(workspaceKey, data),
  });
  const remove = useMutation({
    mutationFn: () => api.workspace.removeMember(member.user_id),
    onSuccess: () => client.invalidateQueries({ queryKey: workspaceKey }),
  });

  return (
    <li aria-label={member.email} className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{member.email}</span>
        {isMe && <span className="text-sm text-muted-foreground">(you)</span>}
        <div className="ml-auto flex items-center gap-2">
          {canChangeRoles ? (
            <Select
              aria-label={`Role for ${member.email}`}
              className="w-28"
              value={member.role}
              disabled={setRole.isPending}
              onChange={(e) => setRole.mutate(e.target.value as WorkspaceRole)}
            >
              <option value="owner">Owner</option>
              <option value="admin">Admin</option>
              <option value="member">Member</option>
            </Select>
          ) : (
            <Badge>{roleName[member.role]}</Badge>
          )}
          {canRemove &&
            (confirm ? (
              <span className="flex items-center gap-1" role="group" aria-label={`Remove ${member.email}?`}>
                <Button size="sm" variant="destructive" onClick={() => remove.mutate()} disabled={remove.isPending}>
                  Remove
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>
                  Keep
                </Button>
              </span>
            ) : (
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setConfirm(true)}>
                Remove
              </Button>
            ))}
        </div>
      </div>
      <ErrorNote error={setRole.error ?? remove.error} />
    </li>
  );
}

function InvitesSection() {
  const invites = useQuery({ queryKey: invitesKey, queryFn: api.workspace.invites });
  const [created, setCreated] = useState<InviteCreated | null>(null);
  return (
    <Card className="space-y-4">
      <div>
        <h2 className="font-semibold">Invites</h2>
        <p className="text-sm text-muted-foreground">
          Invite someone by email, then send them the link. It works once, for 7 days.
        </p>
      </div>
      <InviteForm onCreated={setCreated} />
      {created && <NewInviteLink invite={created} onDone={() => setCreated(null)} />}
      <ErrorNote error={invites.error} />
      {invites.data && invites.data.length > 0 && (
        <ul className="space-y-2">
          {invites.data.map((i) => (
            <InviteRow key={i.id} invite={i} />
          ))}
        </ul>
      )}
      {invites.data?.length === 0 && <p className="text-sm text-muted-foreground">No invites sent yet.</p>}
    </Card>
  );
}

function InviteForm({ onCreated }: { onCreated: (i: InviteCreated) => void }) {
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<InviteRole>("member");
  const send = useMutation({
    mutationFn: () => api.workspace.invite(email.trim(), role),
    onSuccess: (data) => {
      setEmail("");
      onCreated(data);
      client.invalidateQueries({ queryKey: invitesKey });
    },
  });
  const problem = send.error instanceof ApiError ? send.error.fieldMessage("email") : undefined;
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (email.trim()) send.mutate();
  };
  return (
    <form onSubmit={onSubmit} className="space-y-2" noValidate>
      <Field id="invite-email" label="Email to invite" error={problem}>
        {(p) => (
          <div className="flex gap-2">
            <Input {...p} type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            <Select aria-label="Role" className="w-28" value={role} onChange={(e) => setRole(e.target.value as InviteRole)}>
              <option value="member">Member</option>
              <option value="admin">Admin</option>
            </Select>
            <Button type="submit" disabled={!email.trim() || send.isPending}>
              Invite
            </Button>
          </div>
        )}
      </Field>
      {send.error && !problem && <ErrorNote error={send.error} />}
    </form>
  );
}

/** The link is shown once, because AgentDesk keeps only a hash of the token. */
function NewInviteLink({ invite, onDone }: { invite: InviteCreated; onDone: () => void }) {
  const link = `${window.location.origin}/invite/${invite.token}`;
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };
  return (
    <div role="status" className="space-y-2 rounded-md border border-border bg-muted p-3">
      <p className="text-sm">
        Send this link to {invite.email}. It's shown only now, so copy it before you close this.
      </p>
      <div className="flex gap-2">
        <Input aria-label="Invite link" readOnly value={link} onFocus={(e) => e.target.select()} className="font-mono" />
        <Button variant="outline" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </Button>
        <Button variant="ghost" onClick={onDone}>
          Close
        </Button>
      </div>
    </div>
  );
}

function InviteRow({ invite }: { invite: Invite }) {
  const client = useQueryClient();
  const revoke = useMutation({
    mutationFn: () => api.workspace.revokeInvite(invite.id),
    onSuccess: () => client.invalidateQueries({ queryKey: invitesKey }),
  });
  const when =
    invite.status === "valid"
      ? `expires ${day(invite.expires_at)}`
      : invite.status === "accepted" && invite.accepted_at
        ? `joined ${day(invite.accepted_at)}`
        : `sent ${day(invite.created_at)}`;
  return (
    <li aria-label={`Invite to ${invite.email}`} className="space-y-2 rounded-md border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{invite.email}</span>
        <Badge>{roleName[invite.role]}</Badge>
        <Badge>{statusName[invite.status]}</Badge>
        <span className="text-xs text-muted-foreground">
          {when}
          {invite.invited_by ? `, by ${invite.invited_by}` : ""}
        </span>
        {invite.status === "valid" && (
          <Button size="sm" variant="ghost" className="ml-auto text-destructive" onClick={() => revoke.mutate()} disabled={revoke.isPending}>
            Revoke
          </Button>
        )}
      </div>
      <ErrorNote error={revoke.error} />
    </li>
  );
}
