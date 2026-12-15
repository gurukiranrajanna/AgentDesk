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
             "    if user is None:\n        raise ApiError(401", "    if False:\n        raise ApiError(401",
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
             'app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])', "pass",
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
