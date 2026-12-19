"""AD-65: the hosting guide, user guide and launch checklist exist, link to each other, and name real things."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
GUIDES = ("hosting.md", "user-guide.md", "launch-checklist.md")
LINK = re.compile(r"\]\(([^)#]+)\)")


def test_each_guide_links_only_to_files_that_exist():
    for name in GUIDES:
        text = (DOCS / name).read_text()
        for target in LINK.findall(text):
            if target.startswith("http"):
                continue
            assert (DOCS / target).exists(), f"{name} links to missing {target}"


def test_the_hosting_guide_names_every_value_render_asks_for():
    render = yaml.safe_load((ROOT / "render.yaml").read_text())
    asked = {v["key"] for v in render["services"][0]["envVars"] if v.get("sync") is False}
    guide = (DOCS / "hosting.md").read_text()
    assert asked and all(key in guide for key in asked), asked


def test_the_hosting_guide_names_both_vercel_settings():
    guide = (DOCS / "hosting.md").read_text()
    vercel = (ROOT / "frontend" / "vercel.json").read_text()
    for key in ("AGENTDESK_API_URL", "AGENTDESK_PROXY_SECRET"):
        assert key in guide and key in vercel


def test_the_guides_name_routes_the_backend_really_has(app):
    paths = {getattr(route, "path", "") for route in app.routes}
    for route in app.routes:  # routers included with include_router keep their own routes
        router = getattr(route, "original_router", None)
        paths |= {getattr(r, "path", "") for r in getattr(router, "routes", [])}
    guide = (DOCS / "hosting.md").read_text()
    for path in re.findall(r"PUBLIC_URL(/api/[a-z/_]+)", guide):
        assert path in paths, f"hosting.md names {path}, which the backend doesn't serve"


def test_the_readme_points_to_the_guides():
    readme = (ROOT / "README.md").read_text()
    for name in GUIDES:
        assert f"docs/{name}" in readme
