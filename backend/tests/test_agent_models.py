"""AD-159: each agent can run on its own key and model, so cheap and local models take the routine roles."""
from app.runners import Target
from app.runners.stub import StubRunner
from tests.chat_helpers import KEY, post, runs, setup_team
from tests.slack_helpers import join

OPENAI_KEY = "sk-proj-openai-test-key-1234"


def agent_by(client, pid, handle):
    return next(a for a in client.get(f"/api/projects/{pid}/agents").json() if a["handle"] == handle)


def set_model(client, pid, handle, **body):
    return client.patch(f"/api/projects/{pid}/agents/{agent_by(client, pid, handle)['id']}", json=body)


def recording_factory(app):
    """Each call gets a stub that answers as the model it was asked for, so runs record that model."""
    seen, scripted = [], {}

    def build(api_key, target=None):
        seen.append(target)
        stub = StubRunner(scripted.pop(target.model, []) if target else [])
        stub.model = target.model or "claude-opus-5-5"
        return stub

    app.state.runner_factory = build
    return seen, scripted


def test_a_delegation_chain_mixes_a_paid_and_a_local_model(owner_client, app):
    pid = setup_team(owner_client)  # the project runs on the default Anthropic key
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    assert set_model(owner_client, pid, "se1", llm_key_id=local["id"], model="qwen3:8b").status_code == 200
    seen, scripted = recording_factory(app)
    scripted[""] = ["@se1 please build the login form"]  # the CTO, on the project's key, hands off
    scripted["qwen3:8b"] = ["Built it."]  # @se1, on the local model, answers

    post(owner_client, pid, "@cto plan the login form")

    assert seen == [
        Target(provider="anthropic", model="", base_url=""),
        Target(provider="ollama", model="qwen3:8b", base_url="http://localhost:11434"),
    ]
    log = {r["depth"]: r["model"] for r in runs(owner_client, pid)}
    assert log == {0: "claude-opus-5-5", 1: "qwen3:8b"}  # the run log names each step's model


def test_the_agent_list_says_what_each_agent_runs_on(owner_client):
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    openai = owner_client.post("/api/keys", json={"provider": "openai", "api_key": OPENAI_KEY, "is_default": False}).json()
    set_model(owner_client, pid, "tester", llm_key_id=local["id"])
    set_model(owner_client, pid, "cto", llm_key_id=openai["id"], model="gpt-6-luna")

    tester, cto, ceo = (agent_by(owner_client, pid, h) for h in ("tester", "cto", "ceo"))
    assert tester["runs_on"] == {"provider": "ollama", "provider_name": "Ollama", "model": "llama3.2", "paid": False,
                                 "source": "agent"}
    assert cto["runs_on"] == {"provider": "openai", "provider_name": "OpenAI", "model": "gpt-6-luna", "paid": True,
                              "source": "agent"}
    assert ceo["runs_on"]["source"] == "project" and ceo["runs_on"]["paid"] is True
    assert ceo["llm_key_id"] is None and ceo["model"] is None
    assert OPENAI_KEY not in str(cto) and KEY not in str(ceo)


def test_no_key_anywhere_means_no_runs_on(owner_client):
    pid = setup_team(owner_client, with_key=False)
    assert agent_by(owner_client, pid, "ceo")["runs_on"] is None


def test_null_goes_back_to_the_projects_key_and_a_new_key_drops_the_old_model(owner_client):
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    openai = owner_client.post("/api/keys", json={"provider": "openai", "api_key": OPENAI_KEY, "is_default": False}).json()
    set_model(owner_client, pid, "se1", llm_key_id=local["id"], model="qwen3:8b")

    switched = set_model(owner_client, pid, "se1", llm_key_id=openai["id"]).json()
    assert switched["model"] is None and switched["runs_on"]["model"] == "gpt-6.2-sol"
    renamed = set_model(owner_client, pid, "se1", name="Engineer").json()  # other edits keep the key
    assert renamed["llm_key_id"] == openai["id"] and renamed["name"] == "Engineer"

    back = set_model(owner_client, pid, "se1", llm_key_id=None).json()
    assert back["llm_key_id"] is None and back["model"] is None and back["runs_on"]["source"] == "project"


def test_a_model_needs_a_key(owner_client):
    pid = setup_team(owner_client)
    r = set_model(owner_client, pid, "se1", model="qwen3:8b")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "body.model"
    r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Bot", "handle": "bot", "model": "x"})
    assert r.status_code == 422


def test_a_model_name_is_checked(owner_client):
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    assert set_model(owner_client, pid, "se1", llm_key_id=local["id"], model="bad model; rm").status_code == 422


def test_an_agent_can_only_use_your_own_key(owner_client, app):
    pid = setup_team(owner_client)
    bob = join(app, owner_client, "bob@example.com", role="admin")
    bobs = bob.post("/api/keys", json={"provider": "openai", "api_key": OPENAI_KEY}).json()

    assert set_model(owner_client, pid, "se1", llm_key_id=bobs["id"]).status_code == 404
    assert set_model(owner_client, pid, "se1", llm_key_id=99999).status_code == 404
    r = owner_client.post(f"/api/projects/{pid}/agents", json={"name": "Bot", "handle": "bot", "llm_key_id": bobs["id"]})
    assert r.status_code == 404
    # Bob, who may edit agents, can point one at his own key.
    assert set_model(bob, pid, "se1", llm_key_id=bobs["id"]).json()["runs_on"]["source"] == "agent"


def test_a_member_who_leaves_stops_paying_for_the_agent(owner_client, app):
    pid = setup_team(owner_client)
    bob = join(app, owner_client, "bob@example.com", role="admin")
    bobs = bob.post("/api/keys", json={"provider": "openai", "api_key": OPENAI_KEY}).json()
    set_model(bob, pid, "se1", llm_key_id=bobs["id"])
    members = owner_client.get("/api/workspace").json()["members"]
    bob_id = next(m["user_id"] for m in members if m["email"] == "bob@example.com")

    assert owner_client.delete(f"/api/workspace/members/{bob_id}").status_code == 204

    assert agent_by(owner_client, pid, "se1")["runs_on"]["source"] == "project"
    seen, _ = recording_factory(app)
    post(owner_client, pid, "@se1 hello")
    assert seen == [Target(provider="anthropic", model="", base_url="")]


def test_a_deleted_key_falls_back_to_the_project(owner_client):
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    set_model(owner_client, pid, "se1", llm_key_id=local["id"], model="qwen3:8b")
    assert owner_client.delete(f"/api/keys/{local['id']}").status_code == 204
    se1 = agent_by(owner_client, pid, "se1")
    assert se1["llm_key_id"] is None and se1["runs_on"]["source"] == "project"


def test_workflow_agent_steps_use_the_agents_model(owner_client, app):
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    set_model(owner_client, pid, "tester", llm_key_id=local["id"], model="qwen3:8b")
    seen, _ = recording_factory(app)
    step = {"id": "check", "type": "agent", "agent": "tester", "prompt": "Check it"}
    wf = owner_client.post(f"/api/projects/{pid}/workflows", json={"name": "check", "definition": {"inputs": [], "steps": [step]}})
    assert wf.status_code == 201, wf.text
    assert owner_client.post(f"/api/workflows/{wf.json()['id']}/publish").status_code == 200
    post(owner_client, pid, "@flow:check")
    assert Target(provider="ollama", model="qwen3:8b", base_url="http://localhost:11434") in seen


def test_the_reviewer_runs_on_its_own_model(owner_client, app):
    """AD-160's reviewer is an agent too, so it can check replies on a free local model (AD-159)."""
    pid = setup_team(owner_client)
    local = owner_client.post("/api/keys", json={"provider": "ollama", "is_default": False}).json()
    assert set_model(owner_client, pid, "tester", llm_key_id=local["id"], model="qwen3:8b").status_code == 200
    tester = agent_by(owner_client, pid, "tester")["id"]
    assert owner_client.patch(f"/api/projects/{pid}", json={"evaluator_agent_id": tester}).status_code == 200
    seen, scripted = recording_factory(app)
    scripted[""] = ["Plan: build the form."]
    scripted["qwen3:8b"] = ["VERDICT: PASS - fine."]

    post(owner_client, pid, "@cto plan the login form")

    assert [t.model for t in seen] == ["", "qwen3:8b"]
    assert seen[1].provider == "ollama"
