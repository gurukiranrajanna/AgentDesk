import pytest

from app.headers import HEADERS


@pytest.mark.parametrize("path", ["/api/health", "/api/nope"])
def test_responses_carry_the_agreed_headers(client, path):
    r = client.get(path)
    for name, value in HEADERS.items():
        assert r.headers.get(name) == value


def test_csp_blocks_framing_and_foreign_scripts():
    csp = HEADERS["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-eval" not in csp
