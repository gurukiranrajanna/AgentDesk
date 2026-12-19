# AgentDesk V2 security checklist (AD-66)

Reviewed on branch `AD-66-hardening-load-test`, December 2026, for a hosted, multi-user AgentDesk.

"Guarded" means `backend/scripts/check_security_tests.py` switches the control off and its tests fail. Run it from `backend/` before a release:

```bash
python scripts/check_security_tests.py
```

## In the code

| Area | Control | Where | Guarded |
| --- | --- | --- | --- |
| Sign-in | Every API route needs a signed-in session | `app/auth.py` | yes (AD-19) |
| Sign-in | Passwords hashed with scrypt, never stored | `app/passwords.py` | tests only |
| Sign-in | Repeated failed sign-ins are refused for a while | `app/routes/auth.py`, `app/ratelimit.py` | yes (AD-82) |
| Sessions | Session cookie is signed, HttpOnly and SameSite=Strict | `app/sessions.py`, `app/routes/auth.py` | tests only |
| Sessions | Through an https public address, both cookies are Secure and HSTS is sent | `app/routes/auth.py`, `app/headers.py` | yes (AD-66, new) |
| Requests | Every change needs the CSRF token | `app/csrf.py` | yes (AD-81) |
| Requests | Only local origins and the public address are accepted | `app/security_net.py` | yes (AD-20) |
| Pages | Content security policy, no framing, no referrer | `app/headers.py` | yes (AD-84) |
| Workspaces | Each workspace only sees its own rows | `app/tenancy.py` | yes (AD-38, new) |
| Workspaces | Roles limit what members can change | `app/permissions.py` | yes (AD-39, new) |
| Invites | An invite only works for the address it was sent to, for 7 days, once | `app/workspaces.py` | yes (AD-37, new) |
| Invites | Invite tokens are stored hashed and shown once | `app/workspaces.py` | tests only |
| Audit | Every change is written to the audit log | `app/audit.py` | tests only |
| LLM keys | Keys are encrypted at rest; the browser only sees the last four characters | `app/routes/keys.py`, `app/crypto.py` | yes (AD-15) |
| LLM keys | Keys and tokens are redacted from logs | `app/redact.py` | yes (AD-83) |
| Spending | A daily spend cap stops agent runs | `app/usage.py` | tests only |
| Agents | Documents and pasted text are passed as untrusted data | `app/untrusted.py` | yes (AD-76) |
| Flows | Webhooks only to allowed hosts, with the flow secret | `app/flows.py` | yes (AD-31, AD-32) |
| Slack | Only requests signed by Slack, under five minutes old | `app/slack/verify.py` | yes (AD-58, new) |
| Slack | The install link is signed, so it can't be forged | `app/slack/oauth.py` | yes (AD-57, new) |
| Backups | Scheduled backups need a secret of at least 32 characters | `app/routes/backups.py`, `app/config.py` | yes (AD-148, new) |
| Backups | The database password never appears on a command line; bucket keys never in errors | `app/backup_store.py` | tests only |
| Startup | The server refuses to start without its secrets | `app/config.py` | yes (AD-77) |
| Load | Open live streams don't hold database connections; chat work is capped | `app/routes/messages.py`, `app/chat/service.py` | tests only (AD-66) |
| CI | gitleaks, pip-audit and npm audit on every pull request | `.github/workflows/ci.yml` | CI (AD-142) |

## Found and fixed in this review

- **Under load, the server ran out of database connections.** Each open live stream kept one for as long as it stayed open, so 80 people sending at once got 321 errors. Streams now give theirs back straight away, waiting streams no longer hold server threads, and at most `AGENTDESK_CHAT_WORKERS` messages are answered at once. The same load now runs with no errors on SQLite and Postgres.
- **SQLite writes failed with "database is locked" under load.** SQLite now uses write-ahead logging and waits up to 30 seconds for a lock.
- **Cookies weren't marked Secure on a hosted server.** Requests that come in through an https public address now get Secure cookies and HSTS. The same server reached at localhost, as on a laptop with a tunnel for Slack, keeps plain cookies so signing in still works.

## For the person hosting it

These depend on the host, so the code can't check them:

- Serve it only over https, and set `AGENTDESK_PUBLIC_URL` to the https address.
- Keep `AGENTDESK_MASTER_KEY`, `AGENTDESK_SESSION_SECRET`, `AGENTDESK_BACKUP_CRON_SECRET` and the Slack secrets in the host's secret settings, never in the repository.
- Keep the master key somewhere safe outside the host as well. Without it the stored LLM keys can't be read, even from a backup.
- Turn on backups (AD-148, AD-149) and restore one into an empty database once to check it.
- Protect the `main` branch (AD-144, waiting for the repository owner to turn the ruleset on).
- Run the load test against the hosted server with the stub runner before opening it to others (see `backend/scripts/load_test.py`).
