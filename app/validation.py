from __future__ import annotations

import re
import uuid
from copy import deepcopy
from typing import Any

import yaml


class ValidationError(ValueError):
    """A candidate is not a safe, structurally valid automation."""


ID_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
VALID_MODES = {"single", "restart", "queued", "parallel"}
SECTIONS = (("triggers", "trigger"), ("conditions", "condition"), ("actions", "action"))


def load_yaml_list(text: str) -> list[dict[str, Any]]:
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValidationError(f"Malformed YAML: {exc}") from exc
    if value is None:
        value = []
    if not isinstance(value, list):
        raise ValidationError("AI automation file must contain a YAML list")
    result: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValidationError(f"Automation at index {index} must be a mapping")
        result.append(item)
    validate_collection(result)
    return result


def dump_yaml_list(items: list[dict[str, Any]]) -> str:
    if not items:
        return "[]\n"
    return yaml.safe_dump(
        items,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )


def parse_candidate(candidate: dict[str, Any] | str) -> dict[str, Any]:
    if isinstance(candidate, str):
        try:
            parsed = yaml.safe_load(candidate)
        except yaml.YAMLError as exc:
            raise ValidationError(f"Malformed YAML/JSON: {exc}") from exc
    else:
        parsed = deepcopy(candidate)
    if not isinstance(parsed, dict):
        raise ValidationError("Automation definition must be a mapping")
    if "enabled" in parsed:
        enabled = parsed.pop("enabled")
        if not isinstance(enabled, bool):
            raise ValidationError("enabled must be a boolean")
        parsed["initial_state"] = enabled
    validate_automation(parsed, require_id=False)
    return parsed


def validate_automation(item: dict[str, Any], *, require_id: bool = True) -> None:
    alias = item.get("alias")
    if not isinstance(alias, str) or not alias.strip():
        raise ValidationError("alias is required and must be a non-empty string")
    automation_id = item.get("id")
    if require_id and automation_id is None:
        raise ValidationError("id is required")
    if automation_id is not None:
        automation_id = str(automation_id)
        if not ID_PATTERN.fullmatch(automation_id):
            raise ValidationError(
                "id must be 1-128 characters containing only letters, numbers, ., _, or -"
            )
    for plural, singular in SECTIONS:
        if plural in item and singular in item:
            raise ValidationError(f"Use either {plural} or {singular}, not both")
        value = item.get(plural, item.get(singular))
        if plural in {"triggers", "actions"} and value is None:
            raise ValidationError(f"{plural} (or {singular}) is required")
        if value is not None and not isinstance(value, (list, dict)):
            raise ValidationError(f"{plural} must be a list or mapping")
    mode = item.get("mode", "single")
    if mode not in VALID_MODES:
        raise ValidationError(f"mode must be one of {sorted(VALID_MODES)}")
    if "initial_state" in item and not isinstance(item["initial_state"], bool):
        raise ValidationError("initial_state must be a boolean")
    if "max" in item and (not isinstance(item["max"], int) or item["max"] < 1):
        raise ValidationError("max must be a positive integer")


def validate_collection(items: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for item in items:
        validate_automation(item)
        automation_id = str(item["id"])
        if automation_id in seen:
            raise ValidationError(f"Duplicate automation id: {automation_id}")
        seen.add(automation_id)


def ensure_id(item: dict[str, Any], existing_ids: set[str]) -> str:
    current = item.get("id")
    if current is not None:
        automation_id = str(current)
        if automation_id in existing_ids:
            raise ValidationError(f"Duplicate automation id: {automation_id}")
        item["id"] = automation_id
        return automation_id
    while True:
        automation_id = f"ai_{uuid.uuid4().hex}"
        if automation_id not in existing_ids:
            item["id"] = automation_id
            return automation_id


def extract_references(value: Any) -> tuple[set[str], set[str]]:
    entities: set[str] = set()
    services: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                if key == "entity_id":
                    if isinstance(child, str):
                        entities.add(child)
                    elif isinstance(child, list):
                        entities.update(x for x in child if isinstance(x, str))
                if key in {"action", "service"} and isinstance(child, str) and "." in child:
                    services.add(child)
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    return entities, services


def summarize_section(value: Any, plural: str, singular: str) -> list[str]:
    section = value.get(plural, value.get(singular, []))
    if isinstance(section, dict):
        section = [section]
    if not isinstance(section, list):
        return []
    summaries: list[str] = []
    for item in section:
        if not isinstance(item, dict):
            summaries.append(str(item))
            continue
        kind = item.get(
            "trigger"
            if plural == "triggers"
            else "condition"
            if plural == "conditions"
            else "action"
        )
        if kind is None and plural == "actions":
            kind = item.get("service")
        summaries.append(str(kind or next(iter(item), "unknown")))
    return summaries
