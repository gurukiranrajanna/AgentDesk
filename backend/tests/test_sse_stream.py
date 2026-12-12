import json
import threading
import time

from tests.chat_helpers import post, setup_team


def read_events(client, url):
    events = []
    with client.stream("GET", url) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        name = None
        for line in r.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
    return events


def test_reply_streams_token_by_token_and_closes(owner_client, stub):
    pid = setup_team(owner_client)
    stub.script("Use SQLite for V1")
    sent = post(owner_client, pid, "@cto pick a database")
    events = read_events(owner_client, f"/api/projects/{pid}/messages/{sent['id']}/stream")
    names = [n for n, _ in events]
    assert names[0] == "run" and names[-1] == "done"
    tokens = [d["text"] for n, d in events if n == "token"]
    assert len(tokens) > 1 and "".join(tokens) == "Use SQLite for V1"
    run_done = next(d for n, d in events if n == "run_done")
    assert run_done["status"] == "done"
    reply = next(d for n, d in events if n == "message")
    assert reply["content"] == "Use SQLite for V1" and reply["id"] == run_done["reply_message_id"]


def test_failures_and_system_messages_are_streamed(owner_client, stub):
    pid = setup_team(owner_client, with_key=False)
    sent = post(owner_client, pid, "@cto hi @ghost")
    events = read_events(owner_client, f"/api/projects/{pid}/messages/{sent['id']}/stream")
    system = [d["content"] for n, d in events if n == "message"]
    assert any("@ghost" in c for c in system) and any("No LLM key" in c for c in system)
    assert next(d for n, d in events if n == "run_done")["status"] == "failed"


def test_live_stream_waits_for_tokens(app, stub):
    """A stream opened before the reply is ready waits for it, then closes."""
    stream = app.state.streams.open(12345)

    def later():
        time.sleep(0.2)
        stream.publish("token", {"run_id": 1, "text": "hi"})
        time.sleep(0.3)
        stream.close()

    threading.Thread(target=later).start()
    got, done = stream.wait(0, timeout=5)
    assert [e.name for e in got] == ["token"] and not done
    got, done = stream.wait(1, timeout=5)
    assert [e.name for e in got] == ["done"] and done


def test_old_message_stream_just_ends(owner_client, app):
    pid = setup_team(owner_client)
    sent = post(owner_client, pid, "no mentions")
    app.state.streams._streams.clear()
    assert read_events(owner_client, f"/api/projects/{pid}/messages/{sent['id']}/stream") == [("done", {})]


def test_stream_scoped_to_project(owner_client):
    pid = setup_team(owner_client)
    sent = post(owner_client, pid, "hi")
    other = owner_client.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert owner_client.get(f"/api/projects/{other}/messages/{sent['id']}/stream").status_code == 404


def test_hub_drops_old_finished_streams():
    from app.chat.events import StreamHub

    hub = StreamHub(keep=2)
    for i in range(5):
        hub.open(i).close()
    assert hub.get(0) is None and hub.get(4) is not None
