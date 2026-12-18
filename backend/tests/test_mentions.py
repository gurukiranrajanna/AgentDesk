import pytest

from app.chat.mentions import Mention, parse_mentions, project_slug
from app.chat.routing import AgentTarget, FlowTarget, UnknownTarget, route
from app.models import Agent, Project
from tests.workspace_helpers import workspace_id


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("@cto what do you think?", [Mention("agent", "cto")]),
        ("ask @website/cto", [Mention("project_agent", "cto", "website")]),
        ("run @flow:daily-standup now", [Mention("flow", "daily-standup")]),
        ("@CTO, @Se1.", [Mention("agent", "cto"), Mention("agent", "se1")]),
        ("@cto and @cto again", [Mention("agent", "cto")]),
    ],
)
def test_each_form(text, expected):
    assert parse_mentions(text) == expected


def test_mixed_message_keeps_order():
    text = "@ceo please brief @website/tester, then trigger @flow:create-issue and loop in @scrum"
    assert [m.text for m in parse_mentions(text)] == [
        "@ceo", "@website/tester", "@flow:create-issue", "@scrum",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "mail me at owner@example.com",
        "see path/@cto",
        "no mention here",
        "`@cto` is a handle",
        "```\n@flow:x\n```",
        "@ alone",
        "@1abc starts with a digit",
    ],
)
def test_not_mentions(text):
    assert parse_mentions(text) == []


def test_too_long_handle_is_not_cut_short():
    assert parse_mentions("@" + "a" * 40) == []


def test_project_slug():
    assert project_slug("My Website v2!") == "my-website-v2"


@pytest.fixture
def world(session):
    here = Project(workspace_id=workspace_id(session), name="Website")
    other = Project(workspace_id=workspace_id(session), name="Mobile App")
    session.add_all([here, other])
    session.flush()
    cto = Agent(project_id=here.id, name="CTO", handle="cto")
    tester = Agent(project_id=other.id, name="Tester", handle="tester")
    session.add_all([cto, tester])
    session.commit()
    return here, cto, tester


def test_route_each_form(session, world):
    here, cto, tester = world
    targets = route(session, here, "@cto @mobile-app/tester @flow:standup @ghost @nowhere/cto @mobile-app/cto")
    assert isinstance(targets[0], AgentTarget) and targets[0].agent.id == cto.id
    assert isinstance(targets[1], AgentTarget) and targets[1].agent.id == tester.id
    assert isinstance(targets[2], FlowTarget) and targets[2].name == "standup"
    assert isinstance(targets[3], UnknownTarget) and "@ghost" in targets[3].reason
    assert isinstance(targets[4], UnknownTarget) and "nowhere" in targets[4].reason
    assert isinstance(targets[5], UnknownTarget) and "Mobile App" in targets[5].reason


def test_agent_form_only_looks_in_this_project(session, world):
    here, _, _ = world
    assert isinstance(route(session, here, "@tester")[0], UnknownTarget)
