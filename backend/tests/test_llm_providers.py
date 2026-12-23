"""AD-158: LLM keys for OpenAI, Gemini, Ollama and OpenRouter, next to Anthropic."""
import json

import httpx
import pytest

from app.config import Settings
from app.runners import RunnerError, RunRequest, Target, Turn
from app.runners.claude import ClaudeRunner
from app.runners.factory import make_runner_factory
from app.runners.openai_compat import OpenAICompatRunner
from app.usage import cost_micros
from tests.chat_helpers import post, setup_team

OPENAI_KEY = "sk-proj-openai-test-key-1234"
GEMINI_KEY = "AIzaSy-gemini-test-key-5678"


def add(client, **body):
    return client.post("/api/keys", json=body)


# -- the API ---------------------------------------------------------------------------------------------


def test_providers_list(owner_client):
    r = owner_client.get("/api/keys/providers")
    assert r.status_code == 200
    by_id = {p["id"]: p for p in r.json()}
    assert list(by_id) == ["anthropic", "openai", "gemini", "ollama", "openrouter"]
    assert by_id["anthropic"]["default_model"] == "claude-opus-5-5"
    assert by_id["openai"]["default_model"] == "gpt-6.2-sol"
    assert by_id["gemini"]["default_model"] == "gemini-3.8-flash"
    assert by_id["openrouter"]["default_model"] == ""
    assert by_id["ollama"] == {
        "id": "ollama", "name": "Ollama", "default_model": "llama3.2", "needs_key": False, "takes_base_url": True,
        "default_base_url": "http://localhost:11434", "available": True, "free": True,  # AD-159: free runs
    }
    assert by_id["openai"]["free"] is False


def test_providers_need_an_owner(client):
    assert client.get("/api/keys/providers").status_code == 401


def test_keys_for_every_provider(owner_client):
    assert add(owner_client, api_key="sk-ant-api03-test-abcd").status_code == 201
    openai = add(owner_client, provider="openai", api_key=OPENAI_KEY, is_default=False).json()
    gemini = add(owner_client, provider="gemini", api_key=GEMINI_KEY, model="gemini-3.6-flash", is_default=False).json()
    ollama = add(owner_client, provider="ollama", is_default=False).json()
    router = add(owner_client, provider="openrouter", api_key="sk-or-v1-test-9999", model="openai/gpt-6-luna",
                 is_default=False).json()

    assert openai["model"] == "gpt-6.2-sol" and openai["last4"] == "1234" and openai["base_url"] is None
    assert gemini["model"] == "gemini-3.6-flash"
    assert ollama["model"] == "llama3.2" and ollama["last4"] == "" and ollama["base_url"] == "http://localhost:11434"
    assert router["model"] == "openai/gpt-6-luna"
    listed = owner_client.get("/api/keys").json()
    assert [k["provider"] for k in listed] == ["anthropic", "openai", "gemini", "ollama", "openrouter"]
    assert [k["is_default"] for k in listed] == [True, False, False, False, False]
    assert OPENAI_KEY not in json.dumps(listed) and GEMINI_KEY not in json.dumps(listed)


def test_key_needed_except_for_ollama(owner_client):
    r = add(owner_client, provider="openai")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.api_key"
    assert "OpenAI API key" in r.json()["error"]["message"]


def test_ollama_ignores_a_key_and_takes_its_own_address(owner_client):
    r = add(owner_client, provider="ollama", api_key="not-needed-at-all", base_url="http://192.168.1.20:11434/")
    assert r.status_code == 201
    assert r.json()["last4"] == "" and r.json()["base_url"] == "http://192.168.1.20:11434"


@pytest.mark.parametrize("bad", ["localhost:11434", "ftp://box:11434", "http://u:p@box:11434", "http://box:11434/?x=1"])
def test_ollama_address_must_be_plain_http(owner_client, bad):
    r = add(owner_client, provider="ollama", base_url=bad)
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.base_url"


def test_only_ollama_takes_an_address(owner_client):
    r = add(owner_client, provider="openai", api_key=OPENAI_KEY, base_url="http://evil.example")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.base_url"


def test_openrouter_needs_a_model(owner_client):
    r = add(owner_client, provider="openrouter", api_key="sk-or-v1-test-9999")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.model"


def test_unknown_provider_and_odd_model_names_are_refused(owner_client):
    assert add(owner_client, provider="mystery", api_key=OPENAI_KEY).status_code == 422
    assert add(owner_client, provider="openai", api_key=OPENAI_KEY, model="gpt 6; drop").status_code == 422


def test_hosted_server_refuses_ollama(owner_client, app):
    app.state.settings.hosted = True
    ollama = next(p for p in owner_client.get("/api/keys/providers").json() if p["id"] == "ollama")
    assert ollama["available"] is False
    r = add(owner_client, provider="ollama")
    assert r.status_code == 422
    assert "your own computer" in r.json()["error"]["message"]


def test_change_model(owner_client):
    key = add(owner_client, provider="openai", api_key=OPENAI_KEY).json()
    r = owner_client.patch(f"/api/keys/{key['id']}", json={"model": "gpt-6-luna"})
    assert r.status_code == 200
    assert r.json()["model"] == "gpt-6-luna" and r.json()["last4"] == "1234"
    assert owner_client.patch(f"/api/keys/{key['id']}", json={"model": ""}).status_code == 422


def test_test_key_runs_on_the_keys_provider(owner_client, app, stub):
    key = add(owner_client, provider="gemini", api_key=GEMINI_KEY, model="gemini-3.6-flash").json()
    seen = []
    app.state.runner_factory = lambda api_key, target=None: seen.append((api_key, target)) or stub
    assert owner_client.post(f"/api/keys/{key['id']}/test").json()["ok"] is True
    assert seen == [(GEMINI_KEY, Target(provider="gemini", model="gemini-3.6-flash", base_url=""))]


def test_agents_run_on_the_projects_key(owner_client, app, stub):
    pid = setup_team(owner_client, with_key=False)
    key = add(owner_client, provider="ollama", model="qwen3:8b").json()
    seen = []
    app.state.runner_factory = lambda api_key, target=None: seen.append(target) or stub
    post(owner_client, pid, "@ceo hello")
    assert seen and seen[0] == Target(provider="ollama", model="qwen3:8b", base_url="http://localhost:11434")
    summary = owner_client.get(f"/api/projects/{pid}/summary").json()
    assert summary["key"]["provider"] == "ollama" and summary["key"]["last4"] == ""
    assert key["is_default"] is True


def test_summary_shows_the_keys_model(owner_client, app):
    pid = setup_team(owner_client, with_key=False)
    add(owner_client, provider="openai", api_key=OPENAI_KEY, model="gpt-6-luna")
    app.state.settings.runner = "claude"  # the header only names a real model outside the stub
    assert owner_client.get(f"/api/projects/{pid}/summary").json()["model"] == "gpt-6-luna"


# -- the factory and pricing -----------------------------------------------------------------------------


def test_factory_picks_the_runner_for_the_provider():
    build = make_runner_factory(Settings(runner="claude", llm_timeout_seconds=30, llm_max_retries=3))
    assert isinstance(build("sk-ant-x"), ClaudeRunner)
    assert isinstance(build("sk-ant-x", Target("anthropic", "claude-haiku-5-5")), ClaudeRunner)
    assert build("sk-ant-x", Target("anthropic", "claude-haiku-5-5")).model == "claude-haiku-5-5"
    openai = build(OPENAI_KEY, Target("openai"))
    assert isinstance(openai, OpenAICompatRunner)
    assert (openai.base_url, openai.model, openai.max_retries) == ("https://api.openai.com/v1", "gpt-6.2-sol", 3)
    gemini = build(GEMINI_KEY, Target("gemini"))
    assert gemini.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    ollama = build("", Target("ollama", "llama3.2", "http://box:11434"))
    assert ollama.base_url == "http://box:11434/v1"
    assert "Authorization" not in ollama._client.headers


def test_prices():
    assert cost_micros("gpt-6.2-sol", 1_000_000, 0) == 2_000_000
    assert cost_micros("ollama/llama3.2", 5_000_000, 5_000_000) == 0
    # An unknown model is priced at the highest listed rate, so the cap stops early rather than late.
    assert cost_micros("some-new-model", 0, 1_000_000) == 40_000_000


# -- the OpenAI-compatible runner ------------------------------------------------------------------------


def sse(*parts: str, model="gpt-6.2-sol", usage=(11, 5), finish="stop") -> bytes:
    lines = [{"model": model, "choices": [{"index": 0, "delta": {"content": p}}]} for p in parts]
    lines.append({"model": model, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    lines.append({"model": model, "choices": [], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}})
    body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
    return body.encode()


def runner(handler, provider="openai", model="gpt-6.2-sol", base="https://api.openai.com/v1", key=OPENAI_KEY, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatRunner(key, provider=provider, model=model, base_url=base, client=client, backoff=0, **kw)


REQUEST = RunRequest(system="You are @ceo.", turns=[Turn("user", "Hi"), Turn("assistant", "Hello"), Turn("user", "Plan?")])


def test_run_streams_and_counts_tokens():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=sse("Here ", "is ", "the plan."))

    streamed = []
    result = runner(handler).run(REQUEST, on_text=streamed.append)
    assert streamed == ["Here ", "is ", "the plan."]
    assert result.text == "Here is the plan."
    assert (result.model, result.usage.input_tokens, result.usage.output_tokens) == ("gpt-6.2-sol", 11, 5)
    assert result.stop_reason == "end_turn"
    sent = json.loads(seen[0].content)
    assert seen[0].url == "https://api.openai.com/v1/chat/completions"
    assert seen[0].headers["Authorization"] == f"Bearer {OPENAI_KEY}"
    assert sent["model"] == "gpt-6.2-sol" and sent["stream"] is True
    assert sent["messages"] == [
        {"role": "system", "content": "You are @ceo."},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "Plan?"},
    ]


def test_ollama_runs_are_marked_free():
    r = runner(lambda req: httpx.Response(200, content=sse("ok", model="llama3.2")), provider="ollama",
               model="llama3.2", base="http://localhost:11434/v1", key="")
    assert r.run(REQUEST).model == "ollama/llama3.2"


def test_retries_a_busy_provider_then_answers():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else httpx.Response(200, content=sse("done"))

    assert runner(handler).run(REQUEST).text == "done"
    assert len(calls) == 2


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "bad_key"), (403, "key_forbidden"), (404, "model_unavailable"), (429, "rate_limited"), (400, "bad_request"),
     (500, "provider_error")],
)
def test_errors_become_safe_codes(status, code):
    body = {"error": {"message": f"key {OPENAI_KEY} is wrong"}}
    with pytest.raises(RunnerError) as exc:
        runner(lambda req: httpx.Response(status, json=body), max_retries=0).run(REQUEST)
    assert exc.value.code == code
    assert OPENAI_KEY not in exc.value.message


def test_unreachable_ollama_says_where_it_looked():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(RunnerError) as exc:
        runner(handler, provider="ollama", model="llama3.2", base="http://localhost:11434/v1", key="", max_retries=0).check()
    assert exc.value.code == "provider_unreachable"
    assert "Ollama at http://localhost:11434" in exc.value.message


def test_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(RunnerError) as exc:
        runner(handler, max_retries=0).run(REQUEST)
    assert exc.value.code == "timeout"


def test_refusal_is_billed_and_reported():
    lines = [{"model": "gpt-6.2-sol", "choices": [{"delta": {"refusal": "No."}, "finish_reason": "stop"}]},
             {"model": "gpt-6.2-sol", "choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}}]
    body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines).encode()
    with pytest.raises(RunnerError) as exc:
        runner(lambda req: httpx.Response(200, content=body)).run(REQUEST)
    assert exc.value.code == "refused" and exc.value.usage.output_tokens == 2


def test_check_lists_models_without_spending_tokens():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path))
        return httpx.Response(200, json={"data": [{"id": "models/gemini-3.8-flash"}, {"id": "models/gemini-3.6-flash"}]})

    r = runner(handler, provider="gemini", model="gemini-3.8-flash", base="https://generativelanguage.googleapis.com/v1beta/openai")
    assert r.check() == "gemini-3.8-flash"
    assert seen == [("GET", "/v1beta/openai/models")]


def test_check_matches_ollama_latest_tag():
    r = runner(lambda req: httpx.Response(200, json={"data": [{"id": "llama3.2:latest"}]}), provider="ollama",
               model="llama3.2", base="http://localhost:11434/v1", key="")
    assert r.check() == "llama3.2"


def test_check_names_a_missing_model():
    r = runner(lambda req: httpx.Response(200, json={"data": [{"id": "gpt-6-luna"}]}), model="gpt-7")
    with pytest.raises(RunnerError) as exc:
        r.check()
    assert exc.value.code == "model_unavailable"
    assert "no model called gpt-7" in exc.value.message


def test_check_bad_key():
    with pytest.raises(RunnerError) as exc:
        runner(lambda req: httpx.Response(401, json={})).check()
    assert exc.value.code == "bad_key"
