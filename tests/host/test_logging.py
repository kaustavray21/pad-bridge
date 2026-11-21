import io
import json
import logging

import pytest
from padbridge.logging_setup import REDACTED, configure_logging, redact


@pytest.fixture
def capture():
    def _configure(fmt):
        stream = io.StringIO()
        configure_logging("debug", fmt, stream)
        return stream

    yield _configure
    logging.getLogger("padbridge").handlers.clear()


def test_redact_hides_secret_fields_but_keeps_key_id():
    fields = {
        "pairing_key": "abc",
        "proof": "x",
        "client_nonce": "n",
        "key_id": "pad-01",
        "port": 1,
    }
    assert redact(fields) == {
        "pairing_key": REDACTED,
        "proof": REDACTED,
        "client_nonce": REDACTED,
        "key_id": "pad-01",
        "port": 1,
    }


def test_json_lines_include_fields(capture):
    stream = capture("json")
    logging.getLogger("padbridge.test").info("hello", extra={"fields": {"port": 27200}})
    record = json.loads(stream.getvalue())
    assert record["msg"] == "hello"
    assert record["port"] == 27200
    assert record["logger"] == "padbridge.test"
    assert record["level"] == "info"


def test_text_output_is_key_value_and_redacted(capture):
    stream = capture("text")
    logging.getLogger("padbridge.test").warning(
        "paired", extra={"fields": {"key_id": "pad-01", "pairing_key": "s3cret", "note": "a b"}}
    )
    line = stream.getvalue()
    assert "warning padbridge.test paired" in line
    assert "key_id=pad-01" in line
    assert "s3cret" not in line and f"pairing_key={REDACTED}" in line
    assert 'note="a b"' in line


def test_level_filters_records(capture):
    stream = capture("text")
    logging.getLogger("padbridge").setLevel("WARNING")
    logging.getLogger("padbridge.test").info("hidden")
    assert stream.getvalue() == ""


@pytest.mark.parametrize(
    ("name", "secret"),
    [
        ("pairing_key", True),
        ("key", True),
        ("client_nonce", True),
        ("proof", True),
        ("auth_token", True),
        ("key_id", False),
        ("keyframes", False),
        ("keysym", False),
        ("monkey", False),
        ("tokens_per_second", False),
    ],
)
def test_redaction_matches_whole_words(name, secret):
    assert (redact({name: "v"})[name] == REDACTED) is secret
