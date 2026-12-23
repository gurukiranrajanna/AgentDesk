"""Check that every security control has a test that fails when the control is removed (AD-128).

For each control this copies the backend to a temporary folder, switches the control off with one small
source edit, runs that control's tests and expects them to FAIL. A control whose tests still pass without it
is reported, because then nothing guards it.

Run from backend/:  python scripts/check_security_tests.py   (about a minute; offline)
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Mutation:
    ticket: str
    control: str
    file: str
    old: str
    new: str
    tests: tuple[str, ...]


MUTATIONS = [
    Mutation("AD-19", "owner sign-in is required", "app/auth.py",
             "    if user is None:\n        raise ApiError(401, \"not_signed_in\", \"Sign in to continue.\")\n    member",
             "    if False:\n        raise ApiError(401, \"not_signed_in\", \"Sign in to continue.\")\n    member",
             ("tests/test_auth.py", "tests/test_projects_api.py")),
    Mutation("AD-15", "LLM keys are stored encrypted", "app/routes/keys.py",
             "encrypted_key=request.app.state.cipher.encrypt(plain),", "encrypted_key=plain,",
             ("tests/test_keys.py",)),
    Mutation("AD-16", "the key test really calls the provider", "app/routes/keys.py",
             "model = runner.check()", 'model = "unchecked"',
             ("tests/test_key_test_action.py",)),
    Mutation("AD-20", "the server listens on 127.0.0.1 only", "app/__main__.py",
             'HOST = "127.0.0.1"', 'HOST = "0.0.0.0"',
             ("tests/test_network_lockdown.py",)),
    Mutation("AD-20", "CORS allows only local origins", "app/security_net.py",
             "    if bad:\n", "    if False:\n",
             ("tests/test_network_lockdown.py",)),
    Mutation("AD-20", "non-local Host headers are refused", "app/security_net.py",
             "app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)", "pass",
             ("tests/test_network_lockdown.py",)),
    Mutation("AD-31", "flow webhooks must be on the allowlist", "app/flows.py",
             "if not host or host not in allowed:", "if not host:",
             ("tests/test_flow_allowlist.py",)),
    Mutation("AD-32", "flow calls carry the secret header", "app/flows.py",
             'return {SECRET_HEADER: secret, "Content-Type"', 'return {"Content-Type"',
             ("tests/test_flow_secret_header.py",)),
    Mutation("AD-76", "untrusted text can't close its data block", "app/untrusted.py",
             'body = _OUR_TAG.sub(lambda m: m.group(0).replace("<", "&lt;"), text or "")', 'body = text or ""',
             ("tests/test_injection_guard.py",)),
    Mutation("AD-77", "startup refuses missing secrets", "app/config.py",
             "    if missing:\n        raise MissingSecretError(", "    if False:\n        raise MissingSecretError(",
             ("tests/test_startup_secrets.py",)),
    Mutation("AD-81", "CSRF token is checked", "app/csrf.py",
             "if data is not None and not (sent", "if False and not (sent",
             ("tests/test_csrf.py",)),
    Mutation("AD-82", "sign-in attempts are rate limited", "app/routes/auth.py",
             "    if wait:\n        raise ApiError(", "    if False:\n        raise ApiError(",
             ("tests/test_login_rate_limit.py",)),
    Mutation("AD-83", "secrets are redacted", "app/redact.py",
             "    for pattern in PATTERNS:", "    for pattern in ():",
             ("tests/test_redaction.py",)),
    Mutation("AD-84", "pages can't be framed", "app/headers.py",
             '    "X-Frame-Options": "DENY",\n', "",
             ("tests/test_security_headers.py", "tests/acceptance/test_ad128_security.py")),
    Mutation("AD-84", "content security policy is sent", "app/headers.py",
             '    "Content-Security-Policy": CSP,\n', "",
             ("tests/test_security_headers.py",)),
    # V2 (AD-66 review): the controls a hosted, multi-user AgentDesk adds.
    Mutation("AD-38", "each workspace only sees its own rows", "app/tenancy.py",
             '    if ws is None or state.is_column_load or state.execution_options.get("unscoped"):\n        return',
             "    if True:\n        return",
             ("tests/test_isolation.py",)),
    Mutation("AD-39", "roles limit what members can change", "app/permissions.py",
             "    if not can(m.role, permission):\n        raise forbidden(m, permission)",
             "    if False:\n        raise forbidden(m, permission)",
             ("tests/test_roles.py",)),
    Mutation("AD-37", "an invite only works for the address it was sent to", "app/workspaces.py",
             "    if invite.email != user.email.lower():", "    if False:",
             ("tests/test_workspace_invites.py",)),
    Mutation("AD-37", "an expired invite can't be used", "app/workspaces.py",
             "    if invite.expires_at <= utcnow():", "    if False:",
             ("tests/test_workspace_invites.py",)),
    Mutation("AD-58", "only requests signed by Slack are taken", "app/slack/verify.py",
             "    return hmac.compare_digest(expected, signature)", "    return True",
             ("tests/test_slack_routing.py",)),
    Mutation("AD-57", "the Slack install link can't be forged", "app/slack/oauth.py",
             "    if not hmac.compare_digest(sig, _sign(secret, payload)):\n        return None",
             "    if False:\n        return None",
             ("tests/test_slack_install.py",)),
    Mutation("AD-156", "only requests signed by Discord are taken", "app/discord/verify.py",
             "        key.verify(signature, timestamp.encode() + body)", "        pass",
             ("tests/test_discord_connection.py",)),
    Mutation("AD-156", "one Discord server belongs to one workspace", "app/routes/discord.py",
             "    if other is not None:  # one AgentDesk workspace", "    if False:  # one AgentDesk workspace",
             ("tests/test_discord_connection.py",)),
    Mutation("AD-157", "a Discord link code expires", "app/discord/routing.py",
             "    if row is None or row.expires_at <= utcnow() or not discord_id:",
             "    if row is None or not discord_id:",
             ("tests/test_discord_routing.py",)),
    Mutation("AD-157", "someone removed from the workspace can't ask from Discord", "app/discord/routing.py",
             "    return db.get(User, linked.user_id) if still_in else False",
             "    return db.get(User, linked.user_id)",
             ("tests/test_discord_routing.py",)),
    Mutation("AD-147", "a hosted backend answers only through the Vercel proxy", "app/security_net.py",
             "            if not (sent and hmac.compare_digest(sent.encode(), secret.encode())):",
             "            if False:",
             ("tests/test_hosted.py",)),
    Mutation("AD-147", "the hosted server won't start without a proxy secret", "app/hosted.py",
             "    if not proxy_secret(settings):", "    if False:",
             ("tests/test_hosted.py",)),
    Mutation("AD-148", "scheduled backups need the secret", "app/routes/backups.py",
             'if scheme.lower() != "bearer" or not hmac.compare_digest(', 'if False and not hmac.compare_digest(',
             ("tests/test_scheduled_backup.py",)),
    Mutation("AD-148", "a short scheduled-backup secret stops startup", "app/config.py",
             "    if 0 < len(backup_cron_secret(settings)) < 32:", "    if False:",
             ("tests/test_scheduled_backup.py",)),
    Mutation("AD-66", "cookies are Secure on an https host", "app/routes/auth.py",
             "    secure = served_over_https(request.app.state.settings, request.url.hostname)", "    secure = False",
             ("tests/test_https_cookies.py",)),
    Mutation("AD-66", "an https host sends HSTS", "app/headers.py",
             "        if served_over_https(request.app.state.settings, request.url.hostname):", "        if False:",
             ("tests/test_https_cookies.py",)),
    Mutation("AD-159", "an agent can only use your own key", "app/routes/agents.py",
             "if key is None or key.user_id != user_id:", "if key is None:",
             ("tests/test_agent_models.py",)),
    Mutation("AD-159", "a member who leaves stops paying for agents", "app/keys.py",
             "if key is not None and _in_workspace(session, key.user_id, project.workspace_id):", "if key is not None:",
             ("tests/test_agent_models.py",)),
    Mutation("AD-160", "the reviewer must be one of the project's agents", "app/routes/projects.py",
             "if agent_id is not None and (agent is None or agent.project_id != project.id):",
             "if agent_id is not None and agent is None:",
             ("tests/test_evaluator.py",)),
    Mutation("AD-160", "the reply under review is marked as untrusted data", "app/chat/service.py",
             'answer = untrusted.wrap(f"the reply from @{agent.handle}", reply.content)', "answer = reply.content",
             ("tests/test_evaluator.py",)),
    Mutation("AD-161", "only allowlisted read-only kinds skip approval", "app/actions.py",
             "    if k in SAFE:\n", "    if k in SAFE or (k and k not in ASKS):\n",
             ("tests/test_safe_actions.py",)),
]


def _copy(dest: Path) -> None:
    shutil.copytree(
        BACKEND, dest,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.db", "*.db-*", "backups", ".env"),
    )


def check(m: Mutation) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "backend"
        _copy(root)
        target = root / m.file
        source = target.read_text()
        if source.count(m.old) != 1:
            return False, f"edit not applied: expected the text once in {m.file}, found {source.count(m.old)}"
        target.write_text(source.replace(m.old, m.new))
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *m.tests],
            cwd=root, capture_output=True, text=True,
        )
        if run.returncode == 0:
            return False, "tests still pass with the control removed"
        if run.returncode != 1:
            return False, f"pytest could not run the tests (exit {run.returncode})"
        return True, "tests fail without it"


def main() -> int:
    failures = 0
    for m in MUTATIONS:
        ok, why = check(m)
        failures += not ok
        print(f"{'ok  ' if ok else 'GAP '} {m.ticket:6} {m.control}: {why}")
    print(f"\n{len(MUTATIONS) - failures} of {len(MUTATIONS)} controls are guarded by a failing test.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
