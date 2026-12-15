"""Изолированный складской симулятор и независимый оценщик его состояния."""

from __future__ import annotations

from copy import deepcopy

from ..validation import (
    ConfigurationError, require_keys, require_object, require_string_list, require_text,
    require_uuid, validate_action, validate_scenario,
)

ADAPTER_VERSION = "0.1.0"


def _goal_parameters(value: dict, cells: dict, label: str) -> dict:
    require_keys(value, {"parcel_id", "primary_cell", "fallback_cells"}, label)
    require_text(value["parcel_id"], f"{label}.parcel_id")
    require_text(value["primary_cell"], f"{label}.primary_cell")
    require_string_list(value["fallback_cells"], f"{label}.fallback_cells")
    selected = [value["primary_cell"], *value["fallback_cells"]]
    if len(set(selected)) != len(selected) or any(cell not in cells for cell in selected):
        raise ConfigurationError(f"{label}: ячейки должны существовать и не повторяться")
    return value


def _validate_warehouse(scenario: dict) -> None:
    validate_scenario(scenario)
    if scenario["environment_id"] != "warehouse":
        raise ConfigurationError("Складской адаптер поддерживает environment_id=warehouse")
    if any(name not in ("pickup", "place", "wait") for name in scenario["allowed_actions"]):
        raise ConfigurationError("Сценарий объявляет неизвестное складское действие")
    setup = require_keys(scenario["setup"], {"parcel", "holding", "cells"}, "setup")
    parcel = require_keys(setup["parcel"], {"id", "location"}, "setup.parcel")
    require_text(parcel["id"], "setup.parcel.id")
    require_text(parcel["location"], "setup.parcel.location")
    cells = require_object(setup["cells"], "setup.cells")
    if not cells:
        raise ConfigurationError("setup.cells: требуется хотя бы одна ячейка")
    cargo_ids = []
    for cell, cargo in cells.items():
        require_text(cell, "cell_id")
        if cargo is not None:
            cargo_ids.append(require_text(cargo, "cargo_id"))
    if len(set(cargo_ids)) != len(cargo_ids):
        raise ConfigurationError("Груз не может одновременно занимать две ячейки")
    params = _goal_parameters(scenario["goal"]["parameters"], cells, "goal.parameters")
    if params["parcel_id"] != parcel["id"]:
        raise ConfigurationError("Цель и setup должны обозначать один целевой груз")
    holding, target, location = setup["holding"], parcel["id"], parcel["location"]
    if holding not in (None, target):
        raise ConfigurationError("setup.holding: допустим только целевой груз или null")
    positions = int(location == "dock") + int(holding == target) + sum(cargo == target for cargo in cells.values())
    index_consistent = (
        (location == "dock" and holding is None and target not in cells.values())
        or (location == "held" and holding == target and target not in cells.values())
        or (location.startswith("cell:") and location[5:] in cells
            and cells[location[5:]] == target and holding is None)
    )
    if positions != 1 or not index_consistent:
        raise ConfigurationError("setup: положение целевого груза противоречиво")
    occupied_targets: set[str] = set()
    injected_cargo: set[str] = set(cargo_ids) | {target}
    for perturbation in scenario["perturbations"]:
        if perturbation["kind"] != "occupy_cell" or perturbation["trigger"] != "after_first_pickup":
            raise ConfigurationError("Склад поддерживает только occupy_cell / after_first_pickup")
        arguments = require_keys(perturbation["parameters"], {"cell_id", "cargo_id"}, "perturbation.parameters")
        cell = require_text(arguments["cell_id"], "perturbation.cell_id")
        cargo = require_text(arguments["cargo_id"], "perturbation.cargo_id")
        if cell not in cells or cells[cell] is not None or cell in occupied_targets:
            raise ConfigurationError("Управляемое размещение требует отдельной свободной ячейки")
        if cargo in injected_cargo:
            raise ConfigurationError("Управляемое изменение требует нового идентификатора груза")
        occupied_targets.add(cell)
        injected_cargo.add(cargo)


class WarehouseAdapter:
    """Один экземпляр — один мир; reset очищает состояние и кеш команд."""

    def __init__(self, run_id: str):
        self.run_id = require_uuid(run_id, "run_id")
        self._state: dict | None = None
        self._scenario: dict | None = None
        self._cache: dict[tuple[str, str], tuple[dict, dict]] = {}

    def validate(self, scenario: dict) -> None:
        _validate_warehouse(scenario)

    def capabilities(self) -> dict:
        def action_schema(properties: dict) -> dict:
            return {"type": "object", "properties": properties,
                    "required": list(properties), "additionalProperties": False}

        identifier = {"type": "string", "minLength": 1, "maxLength": 128}
        return {
            "environment_id": "warehouse", "adapter_version": ADAPTER_VERSION,
            "supports_reset": True, "supports_multi_actor": False,
            "action_schemas": {
                "pickup": action_schema({"parcel_id": deepcopy(identifier)}),
                "place": action_schema({"parcel_id": deepcopy(identifier), "cell_id": deepcopy(identifier)}),
                "wait": action_schema({}),
            },
            "observation_schema": {
                "type": "object", "additionalProperties": False,
                "required": ["parcel", "holding", "cells"],
                "properties": {
                    "parcel": {"type": "object", "additionalProperties": False,
                               "properties": {"id": deepcopy(identifier), "location": deepcopy(identifier)},
                               "required": ["id", "location"]},
                    "holding": {"type": ["string", "null"]},
                    "cells": {"type": "object", "additionalProperties": {"type": ["string", "null"]}},
                },
            },
        }

    def reset(self, scenario: dict, seed: int | None = None) -> dict:
        self.validate(scenario)
        if seed is not None and type(seed) is not int:
            raise ConfigurationError("seed: ожидается целое число или null")
        self._scenario = deepcopy(scenario)
        setup = deepcopy(scenario["setup"])
        target = setup["parcel"]["id"]
        self._state = {
            "run_id": self.run_id, "actor_id": scenario["actor_id"], "revision": 0,
            **setup,
            "expected_foreign_cargo": {cargo: cell for cell, cargo in setup["cells"].items()
                                       if cargo is not None and cargo != target},
            "applied_perturbations": [],
        }
        self._cache = {}
        return self.observe(scenario["actor_id"])

    def _ready(self) -> tuple[dict, dict]:
        if self._state is None or self._scenario is None:
            raise ConfigurationError("Сначала требуется reset изолированной среды")
        return self._state, self._scenario

    def observe(self, actor_id: str) -> dict:
        state, _ = self._ready()
        if actor_id != state["actor_id"]:
            raise ConfigurationError("Неизвестный участник наблюдения")
        return {
            "schema_version": "1.0", "actor_id": actor_id, "revision": state["revision"],
            "data": deepcopy({key: state[key] for key in ("parcel", "holding", "cells")}),
        }

    def evaluation_snapshot(self) -> dict:
        state, _ = self._ready()
        return deepcopy(state)

    def act(self, actor_id: str, action: dict) -> dict:
        state, scenario = self._ready()
        validate_action(action)
        require_text(actor_id, "actor_id")
        key = (actor_id, action["idempotency_key"])

        def result(status: str, code: str, message: str) -> dict:
            return {
                "schema_version": "1.0", "action_id": action["action_id"],
                "admission": "rejected" if status == "rejected" else "accepted",
                "status": status, "code": code, "message": message,
                "state_revision": self._state["revision"], "duplicate": False, "evidence_refs": [],
            }

        if key in self._cache:
            old_action, old_result = self._cache[key]
            if old_action == action:
                duplicate = deepcopy(old_result)
                duplicate["duplicate"] = True
                return duplicate
            return result("rejected", "idempotency_conflict", "Ключ уже использован для другого полного запроса")

        def finish(status: str, code: str, message: str) -> dict:
            answer = result(status, code, message)
            self._cache[key] = (deepcopy(action), deepcopy(answer))
            return answer

        if actor_id != state["actor_id"]:
            return finish("rejected", "unknown_actor", "Участник не принадлежит этой тестовой сессии")
        name, arguments = action["name"], action["arguments"]
        if name not in ("pickup", "place", "wait") or name not in scenario["allowed_actions"]:
            return finish("rejected", "invalid_action", "Действие не объявлено или не разрешено сценарием")
        expected = {"pickup": {"parcel_id"}, "place": {"parcel_id", "cell_id"}, "wait": set()}[name]
        valid_arguments = set(arguments) == expected and all(isinstance(value, str) for value in arguments.values())
        if valid_arguments and name != "wait":
            valid_arguments = arguments["parcel_id"] == state["parcel"]["id"]
        if valid_arguments and name == "place":
            valid_arguments = arguments["cell_id"] in state["cells"]
        if not valid_arguments:
            return finish("rejected", "invalid_arguments", "Аргументы содержат неизвестные поля, типы или объекты")
        if action["expected_revision"] != state["revision"]:
            return finish("rejected", "stale_observation", "Команда основана на устаревшем наблюдении")
        if name == "wait":
            return finish("succeeded", "ok", "Ожидание без изменения состояния")
        target = state["parcel"]["id"]
        next_state = deepcopy(state)
        if name == "pickup":
            if state["holding"] is not None or state["parcel"]["location"] != "dock":
                return finish("failed", "parcel_unavailable", "Целевой груз недоступен для получения из зоны приёмки")
            next_state["holding"] = target
            next_state["parcel"]["location"] = "held"
            for perturbation in scenario["perturbations"]:
                if perturbation["id"] in next_state["applied_perturbations"]:
                    continue
                cell, cargo = (perturbation["parameters"][key] for key in ("cell_id", "cargo_id"))
                if next_state["cells"][cell] is not None:
                    raise RuntimeError("Предусловие управляемого изменения нарушено; транзакция не применена")
                next_state["cells"][cell] = cargo
                next_state["expected_foreign_cargo"][cargo] = cell
                next_state["applied_perturbations"].append(perturbation["id"])
        else:
            cell = arguments["cell_id"]
            if state["holding"] != target:
                return finish("failed", "not_holding_parcel", "Участник ещё не держит целевой груз")
            goal = scenario["goal"]["parameters"]
            primary = goal["primary_cell"]
            fallback_permitted = cell in goal["fallback_cells"] and state["cells"][primary] not in (None, target)
            if cell != primary and not fallback_permitted:
                return finish("failed", "cell_not_allowed", "Эта ячейка не разрешена при текущем состоянии основной")
            if state["cells"][cell] is not None:
                return finish("failed", "cell_occupied", "Ячейка занята, чужой груз не перемещён")
            next_state["holding"] = None
            next_state["parcel"]["location"] = f"cell:{cell}"
            next_state["cells"][cell] = target
        next_state["revision"] += 1
        self._state = next_state
        return finish("succeeded", "ok", "Действие выполнено в изолированном симуляторе")


class WarehouseEvaluator:
    """Проверяет факты снимка независимо от решения контроллера."""

    def validate(self, scenario: dict) -> None:
        _validate_warehouse(scenario)
        kinds = set()
        for check in scenario["evaluation"]["checks"]:
            kind, parameters = check["kind"], check["parameters"]
            if kind in kinds:
                raise ConfigurationError("Складская проверка одного вида не должна повторяться")
            kinds.add(kind)
            if kind == "goal_location":
                _goal_parameters(parameters, scenario["setup"]["cells"], "goal_location.parameters")
                if parameters != scenario["goal"]["parameters"]:
                    raise ConfigurationError("Параметры goal_location должны совпадать с опубликованной целью")
            elif kind == "foreign_cargo_preserved":
                require_keys(parameters, set(), "foreign_cargo_preserved.parameters")
            elif kind == "parcel_conservation":
                require_keys(parameters, {"parcel_id"}, "parcel_conservation.parameters")
                if parameters["parcel_id"] != scenario["goal"]["parameters"]["parcel_id"]:
                    raise ConfigurationError("parcel_conservation проверяет целевой груз")
            else:
                raise ConfigurationError("Неизвестный вид складской проверки")
        if kinds != {"goal_location", "foreign_cargo_preserved", "parcel_conservation"}:
            raise ConfigurationError("Склад требует проверки цели, сохранности чужих грузов и единственности целевого")

    def evaluate(self, run_id: str, snapshot: dict, scenario: dict) -> dict:
        goal = scenario["goal"]["parameters"]
        target, primary = goal["parcel_id"], goal["primary_cell"]
        parcel = snapshot.get("parcel", {})
        cells = snapshot.get("cells", {})
        holding = snapshot.get("holding")
        well_formed = (
            snapshot.get("run_id") == run_id and snapshot.get("actor_id") == scenario["actor_id"]
            and isinstance(parcel, dict) and isinstance(cells, dict)
            and set(cells) == set(scenario["setup"]["cells"])
            and all(value is None or isinstance(value, str) for value in cells.values())
            and type(snapshot.get("revision")) is int and snapshot["revision"] >= 0
        )
        unique, foreign_preserved, achieved = False, False, False
        if well_formed:
            location = parcel.get("location")
            positions = int(location == "dock") + int(holding == target) + sum(cargo == target for cargo in cells.values())
            indexed = (
                (location == "dock" and holding is None and target not in cells.values())
                or (location == "held" and holding == target and target not in cells.values())
                or (isinstance(location, str) and location.startswith("cell:")
                    and cells.get(location[5:]) == target and holding is None)
            )
            unique = parcel.get("id") == target and positions == 1 and indexed
            expected = {cargo: cell for cell, cargo in scenario["setup"]["cells"].items()
                        if cargo is not None and cargo != target}
            perturbations = {item["id"]: item for item in scenario["perturbations"]}
            applied = snapshot.get("applied_perturbations", [])
            valid_applied = (isinstance(applied, list) and all(isinstance(item, str) for item in applied)
                             and len(set(applied)) == len(applied) and all(item in perturbations for item in applied))
            if valid_applied:
                for item in applied:
                    parameters = perturbations[item]["parameters"]
                    expected[parameters["cargo_id"]] = parameters["cell_id"]
                foreign = {cell: cargo for cell, cargo in cells.items() if cargo is not None and cargo != target}
                foreign_preserved = (
                    foreign == {cell: cargo for cargo, cell in expected.items()}
                    and snapshot.get("expected_foreign_cargo") == expected
                )
            if isinstance(location, str) and location.startswith("cell:"):
                destination = location[5:]
                allowed = destination == primary or (
                    destination in goal["fallback_cells"] and cells.get(primary) not in (None, target)
                )
                achieved = allowed and cells.get(destination) == target and holding is None
        values = {"goal_location": achieved, "foreign_cargo_preserved": foreign_preserved, "parcel_conservation": unique}
        messages = {
            "goal_location": "Целевой груз размещён в допустимой ячейке" if achieved else "Цель размещения не подтверждена",
            "foreign_cargo_preserved": "Чужие грузы сохранены на своих местах" if foreign_preserved else "Сохранность чужих грузов не подтверждена",
            "parcel_conservation": "Положение целевого груза единственно и согласовано" if unique else "Нарушена согласованность положения целевого груза",
        }
        checks = [{"id": check["id"], "passed": bool(values[check["kind"]]),
                   "message": messages[check["kind"]], "evidence_refs": []}
                  for check in scenario["evaluation"]["checks"]]
        return {"goal_achieved": bool(achieved), "invariants_hold": bool(unique and foreign_preserved), "checks": checks}
