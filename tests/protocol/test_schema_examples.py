"""G04 contract checks: protocol v1 examples validate against the schema."""

import json
import re
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

ROOT = Path(__file__).resolve().parents[2] / "protocol"
SCHEMA = json.loads((ROOT / "schemas/v1/messages.schema.json").read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)
EXAMPLES = ROOT / "examples/v1"
CHANNELS = SCHEMA["x-channels"]
ALL_TYPES = CHANNELS["control"] + CHANNELS["input"]


def _examples(kind: str) -> list[Path]:
    return sorted((EXAMPLES / kind).glob("*.json"))


def test_schema_is_valid_draft_2020_12():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_every_message_type_is_on_exactly_one_channel():
    assert len(ALL_TYPES) == len(set(ALL_TYPES))
    assert {ref["$ref"].rsplit("/", 1)[1] for ref in SCHEMA["oneOf"]} == set(ALL_TYPES)


def test_spec_table_matches_schema_channels():
    spec = (ROOT / "PROTOCOL.md").read_text()
    rows = re.findall(r"^\| `([a-z_]+)`(?: / `([a-z_]+)`)? \| (control|input) \|", spec, re.M)
    documented = {}
    for first, second, channel in rows:
        for name in filter(None, (first, second)):
            documented[name] = channel
    expected = {t: ch for ch, types in CHANNELS.items() for t in types}
    assert documented == expected


@pytest.mark.parametrize("path", _examples("valid"), ids=lambda p: p.stem)
def test_valid_examples(path):
    message = json.loads(path.read_text())
    errors = [e.message for e in VALIDATOR.iter_errors(message)]
    assert not errors, errors


@pytest.mark.parametrize("path", _examples("invalid"), ids=lambda p: p.stem)
def test_invalid_examples_are_rejected(path):
    assert not VALIDATOR.is_valid(json.loads(path.read_text()))


def test_every_type_has_a_valid_example():
    seen = {json.loads(p.read_text())["type"] for p in _examples("valid")}
    assert seen == set(ALL_TYPES)
