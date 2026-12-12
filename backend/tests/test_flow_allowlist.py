"""AD-31: only allowlisted webhook URLs can be called."""
import pytest

from app.flows import UrlNotAllowed, check_url

ALLOWED = ["n8n.example.com"]


def test_allowlisted_https_url_passes():
    assert check_url("https://n8n.example.com/webhook/abc", ALLOWED) == "https://n8n.example.com/webhook/abc"


def test_host_match_ignores_case():
    check_url("https://N8N.Example.com/webhook/abc", ALLOWED)


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.com/webhook/abc",
        "https://n8n.example.com.evil.example/webhook",
        "https://sub.n8n.example.com/webhook",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/webhook",
    ],
)
def test_other_hosts_are_refused(url):
    with pytest.raises(UrlNotAllowed, match="allowlist"):
        check_url(url, ALLOWED)


def test_plain_http_is_refused():
    with pytest.raises(UrlNotAllowed, match="https"):
        check_url("http://n8n.example.com/webhook/abc", ALLOWED)


def test_credentials_in_url_are_refused():
    with pytest.raises(UrlNotAllowed, match="user name"):
        check_url("https://user:pw@n8n.example.com/webhook", ALLOWED)


def test_empty_allowlist_refuses_everything():
    with pytest.raises(UrlNotAllowed):
        check_url("https://n8n.example.com/webhook/abc", [])


def test_malformed_port_is_refused():
    with pytest.raises(UrlNotAllowed, match="valid"):
        check_url("https://n8n.example.com:99999/webhook", ALLOWED)


def test_allowlist_comes_from_settings(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("AGENTDESK_FLOW_ALLOWED_HOSTS", '["n8n.example.com"]')
    assert Settings().flow_allowed_hosts == ["n8n.example.com"]
