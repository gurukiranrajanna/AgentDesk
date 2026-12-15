"""AD-32: every webhook call carries the shared secret header, over HTTPS only."""
import pytest

from app.flows import SECRET_HEADER, FlowNotConfigured, UrlNotAllowed, check_url, webhook_headers

SECRET = "s3cret-for-tests-only-0123456789"


def test_headers_carry_the_secret():
    assert webhook_headers(SECRET)[SECRET_HEADER] == SECRET


@pytest.mark.parametrize("secret", [None, "", "   ", "short"])
def test_no_call_without_a_usable_secret(secret):
    with pytest.raises(FlowNotConfigured, match="AGENTDESK_FLOW_SECRET"):
        webhook_headers(secret)


def test_secret_is_never_sent_over_plain_http():
    with pytest.raises(UrlNotAllowed, match="https"):
        check_url("http://n8n.example.com/webhook/x", ["n8n.example.com"])


def test_secret_setting_does_not_print(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("AGENTDESK_FLOW_SECRET", SECRET)
    s = Settings()
    assert SECRET not in repr(s)
    assert s.flow_secret.get_secret_value() == SECRET


def test_error_does_not_echo_the_secret():
    with pytest.raises(FlowNotConfigured) as exc:
        webhook_headers("short")
    assert "short" not in str(exc.value)
