"""AD-66: load test the chat router against a running AgentDesk.

Start the server with the stub runner, so no LLM is called and no money is spent:

    AGENTDESK_RUNNER=stub python -m app
    python scripts/load_test.py --base-url http://127.0.0.1:8000 --email load@example.com --password load-test-password

Each sender posts messages that mention an agent, then follows the message's live stream until the
reply is done. At the end it checks that every message got exactly one agent reply. It exits 1 if
any request failed, any reply was missing, or the 95th percentile reply time is over --max-p95.
The default target is 20 senders x 10 messages, each sender in its own project.
"""
import argparse
import asyncio
import statistics
import sys
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class Result:
    latencies: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    requests: int = 0


async def sign_in(client: httpx.AsyncClient, email: str, password: str) -> None:
    status = (await client.get("/api/auth/status")).json()
    path = "/api/auth/setup" if status.get("setup_needed") else "/api/auth/login"
    r = await client.post(path, json={"email": email, "password": password})
    r.raise_for_status()
    client.headers["x-csrf-token"] = client.cookies.get("agentdesk_csrf", "")


async def prepare(client: httpx.AsyncClient, senders: int) -> list[int]:
    """One project with one agent per sender, so every message gets exactly one reply.

    (The stub runner echoes the conversation. With two agents in one project, an echoed reply would mention
    the other agent and hand off back and forth until the step limit.)
    """
    if not (await client.get("/api/keys")).json():
        (await client.post("/api/keys", json={"provider": "anthropic", "api_key": "stub-runner-ignores-this"})).raise_for_status()
    projects = []
    stamp = int(time.time())
    for n in range(senders):
        r = await client.post("/api/projects", json={"name": f"Load test {stamp} sender {n}"})
        r.raise_for_status()
        project = r.json()["id"]
        body = {"name": "Helper", "handle": "helper", "system_prompt": "Reply briefly."}
        (await client.post(f"/api/projects/{project}/agents", json=body)).raise_for_status()
        projects.append(project)
    return projects


async def send_one(client: httpx.AsyncClient, project: int, text: str, result: Result, timeout: float) -> None:
    started = time.perf_counter()
    try:
        r = await client.post(f"/api/projects/{project}/messages", json={"content": text})
        result.requests += 1
        if r.status_code != 201:
            result.errors.append(f"post {r.status_code}: {r.text[:200]}")
            return
        message_id = r.json()["id"]
        async with client.stream("GET", f"/api/projects/{project}/messages/{message_id}/stream", timeout=timeout) as s:
            result.requests += 1
            if s.status_code != 200:
                result.errors.append(f"stream {s.status_code}")
                return
            async for line in s.aiter_lines():
                if line.startswith("event: done"):
                    result.latencies.append(time.perf_counter() - started)
                    return
                if line.startswith("event: error"):
                    result.errors.append(f"stream error event for message {message_id}")
        result.errors.append(f"stream for message {message_id} ended without done")
    except httpx.HTTPError as exc:
        result.errors.append(f"{type(exc).__name__}: {exc}")


async def sender(client, project, n, messages, result, timeout):
    for i in range(messages):
        await send_one(client, project, f"@helper load test {n}-{i}", result, timeout)


async def check_replies(client: httpx.AsyncClient, project: int, expected: int, result: Result) -> None:
    """Every owner message should have exactly one agent reply."""
    items, before = [], None
    while True:
        params = {"limit": 200, **({"before": before} if before else {})}
        page = (await client.get(f"/api/projects/{project}/messages", params=params)).json()
        items += page["items"]
        if not page["next_cursor"]:
            break
        before = page["next_cursor"]
    users = sum(1 for m in items if m["sender_type"] == "user")
    agents = sum(1 for m in items if m["sender_type"] == "agent")
    if users != expected:
        result.errors.append(f"expected {expected} owner messages, found {users}")
    if agents != expected:
        result.errors.append(f"expected {expected} agent replies, found {agents}")


async def main_async(args) -> int:
    limits = httpx.Limits(max_connections=args.senders * 2 + 4)
    async with httpx.AsyncClient(base_url=args.base_url, timeout=args.timeout, limits=limits) as client:
        await sign_in(client, args.email, args.password)
        projects = await prepare(client, args.senders)
        result = Result()
        started = time.perf_counter()
        await asyncio.gather(*(sender(client, p, n, args.messages, result, args.timeout) for n, p in enumerate(projects)))
        elapsed = time.perf_counter() - started
        for p in projects:
            await check_replies(client, p, args.messages, result)
    lat = sorted(result.latencies)
    p95 = lat[int(len(lat) * 0.95) - 1] if lat else float("inf")
    print(f"{args.senders} senders x {args.messages} messages in {elapsed:.1f}s ({result.requests / elapsed:.1f} requests/s)")
    if lat:
        print(f"reply time: median {statistics.median(lat):.2f}s, 95th percentile {p95:.2f}s, slowest {lat[-1]:.2f}s")
    for e in result.errors[:20]:
        print("error:", e)
    if result.errors:
        print(f"FAILED: {len(result.errors)} errors")
        return 1
    if p95 > args.max_p95:
        print(f"FAILED: 95th percentile {p95:.2f}s is over {args.max_p95}s")
        return 1
    print("OK: no errors")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Load test the AgentDesk chat router (use the stub runner).")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--senders", type=int, default=20)
    p.add_argument("--messages", type=int, default=10)
    p.add_argument("--timeout", type=float, default=60.0)
    p.add_argument("--max-p95", type=float, default=5.0, help="seconds")
    return asyncio.run(main_async(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
