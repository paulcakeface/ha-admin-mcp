from __future__ import annotations

import pytest

from app.validation import ValidationError, load_yaml_list, parse_candidate


def test_empty_automation_file():
    assert load_yaml_list("[]\n") == []
    assert load_yaml_list("") == []


def test_malformed_yaml():
    with pytest.raises(ValidationError, match="Malformed YAML"):
        load_yaml_list("- alias: [unterminated")


@pytest.mark.parametrize(
    "candidate, message",
    [
        ({"triggers": [], "actions": []}, "alias"),
        ({"alias": "x", "triggers": []}, "actions"),
        (
            {"alias": "x", "triggers": [], "actions": [], "mode": "unsafe"},
            "mode",
        ),
        (
            {"alias": "x", "triggers": [], "actions": [], "initial_state": "yes"},
            "initial_state",
        ),
    ],
)
def test_invalid_automation_structures(candidate, message):
    with pytest.raises(ValidationError, match=message):
        parse_candidate(candidate)


def test_enabled_is_normalized(candidate):
    candidate["enabled"] = False
    normalized = parse_candidate(candidate)
    assert "enabled" not in normalized
    assert normalized["initial_state"] is False
