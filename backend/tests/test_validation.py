"""AD-90: every request input is validated by Pydantic v2 and errors use the standard format."""
import inspect

from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.schemas import In


def test_every_body_model_forbids_unknown_fields(app):
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for param in route.dependant.body_params:
            model = param.field_info.annotation
            assert inspect.isclass(model) and issubclass(model, In), f"{route.path} body must extend schemas.In"


def test_every_path_parameter_is_typed(app):
    for route in app.routes:
        if isinstance(route, APIRoute):
            for param in route.dependant.path_params:
                assert param.field_info.annotation in (int, str), f"{route.path}:{param.name}"


def test_missing_field_gets_422_in_standard_format(owner_client):
    r = owner_client.post("/api/projects", json={})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert err["details"][0]["field"] == "body.name"


def test_wrong_type_gets_422(owner_client):
    r = owner_client.post("/api/projects", json={"name": 123})
    assert r.status_code == 422


def test_unknown_field_is_refused(owner_client):
    r = owner_client.post("/api/projects", json={"name": "Shop", "is_admin": True})
    assert r.status_code == 422
    assert any(d["type"] == "extra_forbidden" for d in r.json()["error"]["details"])


def test_bad_path_parameter_gets_422(owner_client):
    assert owner_client.get("/api/projects/abc").status_code == 422


def test_strings_are_trimmed(owner_client):
    assert owner_client.post("/api/projects", json={"name": "  Shop  "}).json()["name"] == "Shop"


def test_blank_name_is_refused(owner_client):
    assert owner_client.post("/api/projects", json={"name": "   "}).status_code == 422


def test_in_is_a_pydantic_model():
    assert issubclass(In, BaseModel)
