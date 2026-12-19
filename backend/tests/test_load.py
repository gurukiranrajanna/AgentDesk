"""AD-66: the chat router under load, against a real server on a real port with the stub runner."""
import asyncio
import contextlib
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app.chat.events import MessageStream

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import load_test


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(settings):
    """The app on a real port, with a small connection pool so a leak shows quickly."""
    from app.main import create_app

    app = create_app(settings.model_copy(update={"db_pool_size": 4, "db_max_overflow": 2, "chat_workers": 3}))
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not srv.started:
        assert time.time() < deadline, "server didn't start"
        time.sleep(0.05)
    yield app, f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(timeout=10)


def test_many_senders_all_get_one_reply_with_no_errors(server, capsys):
    """More senders than database connections and chat workers: every message still gets its reply."""
    _, url = server
    code = load_test.main(["--base-url", url, "--email", "load@example.com", "--password", "load-test-password",
                           "--senders", "12", "--messages", "3", "--max-p95", "20"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "OK: no errors" in out


def test_open_streams_hold_no_database_connections(server):
    """Streams can stay open for minutes. Each used to keep a database connection, so ten open
    streams used up this server's six and every other request waited, then failed."""
    import httpx

    app, url = server

    async def run():
        async with httpx.AsyncClient(base_url=url, timeout=10) as c:
            await load_test.sign_in(c, "load@example.com", "load-test-password")
            [project] = await load_test.prepare(c, 1)
            ids = []
            for n in range(10):
                r = await c.post(f"/api/projects/{project}/messages", json={"content": f"no mention {n}"})
                ids.append(r.json()["id"])
            for mid in ids:  # streams that stay open, as if each reply were still being written
                app.state.streams._streams[mid] = MessageStream()
            async with contextlib.AsyncExitStack() as stack:
                for mid in ids:
                    r = await stack.enter_async_context(c.stream("GET", f"/api/projects/{project}/messages/{mid}/stream"))
                    assert r.status_code == 200
                started = time.perf_counter()
                r = await c.get("/api/projects", timeout=5)
                assert r.status_code == 200 and time.perf_counter() - started < 2
                for mid in ids:
                    app.state.streams._streams[mid].close()

    asyncio.run(run())


def test_waiting_for_stream_events_wakes_on_publish_from_another_thread():
    stream = MessageStream()

    def later():
        time.sleep(0.1)
        stream.publish("token", {"text": "hi"})

    async def wait():
        threading.Thread(target=later).start()
        started = time.perf_counter()
        got, done = await stream.wait_async(0, timeout=5)
        return got, done, time.perf_counter() - started

    got, done, took = asyncio.run(wait())
    assert [e.name for e in got] == ["token"] and not done and took < 2
    assert stream._waiters == []


def test_waiting_for_stream_events_times_out_quietly():
    got, done = asyncio.run(MessageStream().wait_async(0, timeout=0.05))
    assert got == [] and not done


def test_chat_work_is_capped_at_chat_workers(app, monkeypatch):
    from app.chat import service

    running, peak, lock = 0, 0, threading.Lock()

    class Slow:
        def __init__(self, *a, **k):
            pass

        def handle(self, message_id):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.05)
            with lock:
                running -= 1

    monkeypatch.setattr(service, "ChatService", Slow)
    monkeypatch.setattr(service.tenancy, "bind_to_message", lambda db, mid: None)
    monkeypatch.setattr(service.slack_sync, "follow_thread", lambda db, mid: False)
    threads = [threading.Thread(target=service.dispatch, args=(app.state, n)) for n in range(app.state.settings.chat_workers * 3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == app.state.settings.chat_workers


def test_sqlite_waits_for_a_lock_and_lets_readers_run_during_a_write(tmp_path):
    from app.db import make_engine

    engine = make_engine(f"sqlite:///{tmp_path / 'a.db'}")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert conn.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30000
