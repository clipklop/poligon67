"""Явная проверка структур v1.0 без внешнего JSON Schema runtime."""

from __future__ import annotations

import math
import re
from typing import Any
from uuid import UUID


class ConfigurationError(ValueError):
    """Вход не соответствует поддерживаемому контракту."""


def require_object(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ConfigurationError(f"{label}: ожидается объект")
    if any(not isinstance(key, str) for key in value):
        raise ConfigurationError(f"{label}: ключи должны быть строками")
    return value


def require_keys(value: Any, keys: set[str], label: str, optional: set[str] | None = None) -> dict:
    value = require_object(value, label)
    optional = optional or set()
    missing, extra = keys - value.keys(), value.keys() - keys - optional
    if missing:
        raise ConfigurationError(f"{label}: отсутствуют поля {', '.join(sorted(missing))}")
    if extra:
        raise ConfigurationError(f"{label}: неизвестные поля {', '.join(sorted(extra))}")
    return value


def require_text(value: Any, label: str, maximum: int | None = 128) -> str:
    if not isinstance(value, str) or not value.strip() or (maximum and len(value) > maximum):
        raise ConfigurationError(f"{label}: ожидается непустая строка допустимой длины")
    return value


def require_integer(value: Any, label: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ConfigurationError(f"{label}: ожидается целое число >= {minimum}")
    return value


def require_positive_number(value: Any, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ConfigurationError(f"{label}: ожидается конечное положительное число")
    return float(value)


def require_uuid(value: Any, label: str) -> str:
    require_text(value, label)
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError) as error:
        raise ConfigurationError(f"{label}: ожидается UUID") from error
    if str(parsed) != value.lower():
        raise ConfigurationError(f"{label}: ожидается UUID с дефисами")
    return value


def require_name(value: Any, label: str) -> str:
    require_text(value, label)
    if not re.fullmatch(r"[a-z][a-z0-9_]*", value):
        raise ConfigurationError(f"{label}: неверный идентификатор")
    return value


def require_string_list(value: Any, label: str, *, nonempty: bool = False) -> list[str]:
    if not isinstance(value, list) or (nonempty and not value):
        raise ConfigurationError(f"{label}: ожидается {'непустой ' if nonempty else ''}список")
    for item in value:
        require_text(item, label)
    if len(set(value)) != len(value):
        raise ConfigurationError(f"{label}: повторяющиеся значения")
    return value


def _json_value(value: Any, label: str) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if isinstance(value, list):
        for item in value:
            _json_value(item, label)
        return
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _json_value(item, label)
        return
    raise ConfigurationError(f"{label}: поддерживаются только конечные JSON-значения")


def validate_scenario(scenario: dict) -> None:
    require_keys(scenario, {
        "schema_version", "scenario_id", "scenario_version", "environment_id", "actor_id",
        "goal", "setup", "allowed_actions", "budgets", "evaluation", "perturbations",
    }, "scenario")
    if scenario["schema_version"] != "1.0":
        raise ConfigurationError("Поддерживается только schema_version=1.0")
    for key in ("scenario_id", "scenario_version", "environment_id", "actor_id"):
        require_text(scenario[key], key)
    goal = require_keys(scenario["goal"], {"description", "parameters"}, "goal")
    require_text(goal["description"], "goal.description", None)
    require_object(goal["parameters"], "goal.parameters")
    require_object(scenario["setup"], "setup")
    for name in require_string_list(scenario["allowed_actions"], "allowed_actions", nonempty=True):
        require_name(name, "allowed_actions")
    budgets = require_keys(scenario["budgets"], {"max_actions", "max_seconds", "max_model_calls"}, "budgets")
    require_integer(budgets["max_actions"], "max_actions", 1)
    require_positive_number(budgets["max_seconds"], "max_seconds")
    require_integer(budgets["max_model_calls"], "max_model_calls")
    evaluation = require_keys(scenario["evaluation"], {"checks"}, "evaluation")
    if not isinstance(evaluation["checks"], list) or not evaluation["checks"]:
        raise ConfigurationError("evaluation.checks: ожидается непустой список")
    ids = set()
    for check in evaluation["checks"]:
        require_keys(check, {"id", "kind", "parameters"}, "check")
        require_text(check["id"], "check.id")
        require_text(check["kind"], "check.kind")
        require_object(check["parameters"], "check.parameters")
        if check["id"] in ids:
            raise ConfigurationError("evaluation.checks: идентификатор повторяется")
        ids.add(check["id"])
    if not isinstance(scenario["perturbations"], list):
        raise ConfigurationError("perturbations: ожидается список")
    ids = set()
    for perturbation in scenario["perturbations"]:
        require_keys(perturbation, {"id", "kind", "trigger", "parameters", "controlled"}, "perturbation")
        for key in ("id", "kind", "trigger"):
            require_text(perturbation[key], f"perturbation.{key}")
        require_object(perturbation["parameters"], "perturbation.parameters")
        if perturbation["controlled"] is not True:
            raise ConfigurationError("Управляемое изменение должно содержать controlled=true")
        if perturbation["id"] in ids:
            raise ConfigurationError("perturbations: идентификатор повторяется")
        ids.add(perturbation["id"])
    _json_value(scenario, "scenario")


def validate_action(action: dict) -> None:
    require_keys(action, {"schema_version", "action_id", "idempotency_key", "name", "arguments", "expected_revision"}, "action")
    if action["schema_version"] != "1.0":
        raise ConfigurationError("action.schema_version: ожидается 1.0")
    require_uuid(action["action_id"], "action_id")
    require_text(action["idempotency_key"], "idempotency_key")
    require_name(action["name"], "action.name")
    require_object(action["arguments"], "action.arguments")
    require_integer(action["expected_revision"], "expected_revision")
    _json_value(action, "action")


def validate_observation(observation: dict, actor_id: str) -> None:
    require_keys(observation, {"schema_version", "actor_id", "revision", "data"}, "observation")
    if observation["schema_version"] != "1.0" or observation["actor_id"] != actor_id:
        raise ConfigurationError("observation: неверная версия или участник")
    require_integer(observation["revision"], "observation.revision")
    require_object(observation["data"], "observation.data")
    _json_value(observation, "observation")


def validate_result(result: dict, action_id: str) -> None:
    require_keys(result, {
        "schema_version", "action_id", "admission", "status", "code", "message",
        "state_revision", "duplicate", "evidence_refs",
    }, "result", {"data"})
    if result["schema_version"] != "1.0" or result["action_id"] != action_id:
        raise ConfigurationError("result: неверная версия или action_id")
    if result["status"] not in ("succeeded", "failed", "rejected"):
        raise ConfigurationError("result.status: неизвестное терминальное состояние")
    admission = "rejected" if result["status"] == "rejected" else "accepted"
    if result["admission"] != admission:
        raise ConfigurationError("result: статус не согласуется с admission")
    require_name(result["code"], "result.code")
    if not isinstance(result["message"], str) or type(result["duplicate"]) is not bool:
        raise ConfigurationError("result: неверный тип message или duplicate")
    require_integer(result["state_revision"], "result.state_revision")
    require_string_list(result["evidence_refs"], "result.evidence_refs")
    if "data" in result:
        require_object(result["data"], "result.data")
    _json_value(result, "result")


def validate_decision(decision: dict) -> None:
    require_object(decision, "decision")
    kind = decision.get("kind")
    keys = {"kind", "reason", "plan"}
    if kind == "action":
        keys |= {"name", "arguments"}
    elif kind != "stop":
        raise ConfigurationError("decision.kind: ожидается action или stop")
    require_keys(decision, keys, "decision")
    require_text(decision["reason"], "decision.reason", None)
    if kind == "action":
        require_name(decision["name"], "decision.name")
        require_object(decision["arguments"], "decision.arguments")
    if not isinstance(decision["plan"], list):
        raise ConfigurationError("decision.plan: ожидается список")
    ids = set()
    for item in decision["plan"]:
        require_keys(item, {"id", "label", "status"}, "plan item")
        require_text(item["id"], "plan.id")
        require_text(item["label"], "plan.label", None)
        if item["id"] in ids:
            raise ConfigurationError("plan.id: повторяющийся идентификатор")
        ids.add(item["id"])
        if item["status"] not in ("planned", "active", "succeeded", "failed", "cancelled"):
            raise ConfigurationError("plan.status: неизвестное состояние")
    _json_value(decision, "decision")


def validate_argument_schema(schema: dict) -> None:
    """Fail-closed subset for constrained actions, not a general JSON Schema engine.

    Supports closed objects (all fields required), arrays, scalar types, enum,
    finite bounds and length bounds. Unknown keywords are configuration errors.
    """
    nodes = 0

    def visit(node, depth=0):
        nonlocal nodes
        nodes += 1
        require_object(node, "action schema")
        if depth > 8 or nodes > 128:
            raise ConfigurationError("action schema: превышена допустимая сложность")
        kind = node.get("type")
        allowed = {"type", "description", "enum"}
        if kind == "object":
            allowed |= {"properties", "required", "additionalProperties"}
        elif kind == "array":
            allowed |= {"items", "minItems", "maxItems"}
        elif kind == "string":
            allowed |= {"minLength", "maxLength"}
        elif kind in ("integer", "number"):
            allowed |= {"minimum", "maximum"}
        elif kind not in ("boolean", "null"):
            raise ConfigurationError("action schema: неподдержанный type")
        if node.keys() - allowed:
            raise ConfigurationError("action schema: неподдержанные keywords")
        if "description" in node:
            require_text(node["description"], "schema.description", 1024)
        if kind == "object":
            properties = require_object(node.get("properties"), "schema.properties")
            required = require_string_list(node.get("required", []), "schema.required")
            if node.get("additionalProperties") is not False or set(required) != set(properties):
                raise ConfigurationError("action schema: нужны закрытые objects со всеми required fields")
            if len(properties) > 32:
                raise ConfigurationError("action schema: слишком много properties")
            for name, child in properties.items():
                require_text(name, "schema property", 128)
                visit(child, depth + 1)
        elif kind == "array":
            visit(node.get("items"), depth + 1)
        for low, high in (("minLength", "maxLength"), ("minItems", "maxItems")):
            for field in (low, high):
                if field in node:
                    require_integer(node[field], "schema." + field)
            if low in node and high in node and node[low] > node[high]:
                raise ConfigurationError("action schema: несовместимые пределы длины")
        for field in ("minimum", "maximum"):
            if field in node:
                value = node[field]
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ConfigurationError("action schema: нужен конечный числовой предел")
        if "minimum" in node and "maximum" in node and node["minimum"] > node["maximum"]:
            raise ConfigurationError("action schema: несовместимые числовые пределы")
        if "enum" in node:
            values = node["enum"]
            if not isinstance(values, list) or not 1 <= len(values) <= 64:
                raise ConfigurationError("action schema: неверный enum")
            base = {key: value for key, value in node.items() if key != "enum"}
            for value in values:
                validate_arguments(value, base)

    visit(schema)


def validate_arguments(value, schema: dict) -> None:
    """Validate a JSON value against an already checked constrained schema."""
    kind = schema["type"]
    valid_type = {
        "object": isinstance(value, dict), "array": isinstance(value, list),
        "string": isinstance(value, str), "integer": type(value) is int,
        "number": type(value) in (int, float), "boolean": type(value) is bool,
        "null": value is None,
    }.get(kind, False)
    if not valid_type:
        raise ConfigurationError("action.arguments: неверный тип")
    if type(value) in (int, float) and not math.isfinite(value):
        raise ConfigurationError("action.arguments: недопустимое число")
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        raise ConfigurationError("action.arguments: значение вне enum")
    if kind == "object":
        properties = schema["properties"]
        if set(value) != set(properties):
            raise ConfigurationError("action.arguments: неизвестные или отсутствующие поля")
        for name, child in properties.items():
            validate_arguments(value[name], child)
    elif kind == "array":
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", 4096):
            raise ConfigurationError("action.arguments: неверная длина массива")
        for item in value:
            validate_arguments(item, schema["items"])
    elif kind == "string":
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 16384):
            raise ConfigurationError("action.arguments: неверная длина строки")
    elif kind in ("integer", "number"):
        if ("minimum" in schema and value < schema["minimum"]) or ("maximum" in schema and value > schema["maximum"]):
            raise ConfigurationError("action.arguments: число вне пределов")
