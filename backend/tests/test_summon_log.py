"""AD-44: every summon across projects is logged, run or refused, so each project can see who summoned
whom and when."""
import pytest
from sqlalchemy import select

from app.models import AuditLogEntry, Summon
from tests.chat_helpers import KEY, post, runs
from tests.test_summon_permissions import PEOPLE, _join


@pytest.fixture
def setup(app, owner_client):
    shop = owner_client.post("/api/projects", json={"name": "Shop"}).json()["id"]
    legal = owner_client.post("/api/projects", json={"name": "Legal"}).json()["id"]
    owner_client.post(f"/api/projects/{legal}/agents", json={"name": "Counsel", "handle": "counsel", "colour": "#224466"})
    owner_client.post(f"/api/projects/{shop}/agents", json={"name": "PM", "handle": "pm", "colour": "#446688"})
    owner_client.post("/api/keys", json={"api_key": KEY})
    member = _join(app, owner_client, "member")
    with member:
        yield {"owner": owner_client, "member": member, "shop": shop, "legal": legal}


def log(client, pid):
    r = client.get(f"/api/projects/{pid}/summons")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_summon_that_ran_is_logged_in_both_projects(setup, stub):
    stub.script("Looks fine.")
    post(setup["member"], setup["shop"], "@legal/counsel can we use this font?")
    [row] = log(setup["owner"], setup["shop"])
    assert log(setup["owner"], setup["legal"]) == [row]
    assert row["outcome"] == "ran"
    assert row["reason"] == ""
    assert (row["source_project_name"], row["target_project_name"]) == ("Shop", "Legal")
    assert row["agent_mention"] == "@legal/counsel"
    assert row["by_user"] == PEOPLE["member"]["email"]
    assert row["by_agent"] == ""
    assert row["run_id"] == runs(setup["owner"], setup["shop"])[0]["id"]
    assert row["created_at"]


def test_a_refused_summon_is_logged_with_its_reason(setup, stub):
    setup["owner"].patch(f"/api/projects/{setup['legal']}", json={"summons": "off"})
    post(setup["member"], setup["shop"], "@legal/counsel can we use this font?")
    [row] = log(setup["owner"], setup["legal"])
    assert row["outcome"] == "refused"
    assert row["run_id"] is None
    assert row["reason"] == "Legal doesn't let other projects summon its agents, so @legal/counsel didn't run."


def test_a_handoff_names_the_agent_and_the_person(setup, stub):
    stub.script("@legal/counsel please check the font licence", "Licensed.")
    post(setup["member"], setup["shop"], "@pm is this font ok?")
    [row] = log(setup["owner"], setup["shop"])
    assert row["by_agent"] == "@pm"
    assert row["by_user"] == PEOPLE["member"]["email"]


def test_work_inside_one_project_is_not_logged(setup, stub):
    stub.script("Sure.")
    post(setup["owner"], setup["legal"], "@counsel a question")
    assert log(setup["owner"], setup["legal"]) == []


def test_newest_first_and_other_projects_left_out(setup, owner_client, stub):
    other = owner_client.post("/api/projects", json={"name": "Ops"}).json()["id"]
    stub.script("One.", "Two.", "Three.")
    post(setup["owner"], setup["shop"], "@legal/counsel first")
    post(setup["owner"], setup["shop"], "@legal/counsel second")
    post(setup["owner"], other, "@shop/pm hello")
    shop_log = log(setup["owner"], setup["shop"])
    assert [r["target_project_name"] for r in shop_log] == ["Shop", "Legal", "Legal"]
    assert shop_log[1]["id"] > shop_log[2]["id"]
    assert [r["agent_mention"] for r in log(setup["owner"], setup["legal"])] == ["@legal/counsel"] * 2
    assert log(setup["owner"], other)[0]["agent_mention"] == "@shop/pm"


def test_the_log_outlives_a_deleted_project(setup, stub):
    stub.script("Looks fine.")
    post(setup["owner"], setup["shop"], "@legal/counsel can we use this font?")
    assert setup["owner"].delete(f"/api/projects/{setup['legal']}").status_code == 204
    [row] = log(setup["owner"], setup["shop"])
    assert row["target_project_id"] is None
    assert row["target_project_name"] == "Legal"
    assert row["agent_mention"] == "@legal/counsel"


def test_another_project_id_is_not_found(setup):
    assert setup["owner"].get("/api/projects/9999/summons").status_code == 404


def test_the_log_is_not_in_the_general_audit_log(setup, stub, session):
    stub.script("Looks fine.")
    post(setup["owner"], setup["shop"], "@legal/counsel can we use this font?")
    assert session.scalars(select(Summon)).one().outcome == "ran"
    assert session.scalars(select(AuditLogEntry).where(AuditLogEntry.entity == "summons")).all() == []
