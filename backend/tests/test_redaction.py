import logging

from app.redact import RedactingFilter, redact

KEY = "sk-ant-api03-AbCdEfGhIjKlMnOp-9876"


def test_known_secret_shows_only_last_four():
    out = redact(f"calling with {KEY}", [KEY])
    assert KEY not in out and out.endswith("••••9876")


def test_key_shaped_text_is_caught_without_being_told():
    assert KEY not in redact(f"error: invalid key {KEY}")


def test_bearer_tokens_and_header_secrets_are_masked():
    out = redact("Authorization: Bearer abcdefghijklmnopqrstuv X-Webhook-Secret: x; secret=hunter2hunter2")
    assert "abcdefghijklmnopqrstuv" not in out and "hunter2hunter2" not in out


def test_ordinary_text_is_left_alone():
    text = "Ship the login page by Friday. Ask @cto about tokens in general."
    assert redact(text) == text


def test_log_records_are_redacted(caplog):
    logger = logging.getLogger("agentdesk.test")
    logger.addFilter(RedactingFilter())
    with caplog.at_level(logging.INFO, logger="agentdesk.test"):
        logger.info("provider said %s", KEY)
    assert KEY not in caplog.text and "••••9876" in caplog.text
