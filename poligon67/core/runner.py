"""Общий ограниченный цикл, не зависящий от предметной области."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import re
import time
from typing import Callable
from uuid import uuid4

from .. import __version__
from ..validation import (
    ConfigurationError, require_keys, require_object, require_string_list, require_text,
    require_uuid, validate_action, validate_decision, validate_observation, validate_result,
    validate_scenario,
)
from .events import ArtifactError, EventSink, prepare_output, write_json
from .interfaces import Controller, EnvironmentAdapter, Evaluator, RunDeadlineExceeded
from .model_budget import (
    ControllerFailure, ModelCallBudget, ModelBudgetExceeded, ModelDeadlineExceeded,
)


class _DeadlineExpired(Exception):
    """Вызов отклонён до исполнения по общему времени запуска."""


def _validate_capabilities(capabilities: dict, scenario: dict) -> None:
    require_keys(capabilities, {
        "environment_id", "adapter_version", "supports_reset", "supports_multi_actor",
        "action_schemas", "observation_schema",
    }, "capabilities")
    if capabilities["environment_id"] != scenario["environment_id"]:
        raise ConfigurationError("Адаптер не соответствует environment_id сценария")
    require_text(capabilities["adapter_version"], "adapter_version")
    if capabilities["supports_reset"] is not True or type(capabilities["supports_multi_actor"]) is not bool:
        raise ConfigurationError("M0 требует адаптер изолированной среды с reset")
    actions = require_object(capabilities["action_schemas"], "action_schemas")
    if any(name not in actions for name in scenario["allowed_actions"]):
        raise ConfigurationError("Сценарий запрашивает действие вне capabilities")
    for schema in actions.values():
        require_object(schema, "action_schema")
    require_object(capabilities["observation_schema"], "observation_schema")


def _validate_evaluation(evaluation: dict, scenario: dict) -> None:
    require_keys(evaluation, {"goal_achieved", "invariants_hold", "checks"}, "evaluation result")
    if type(evaluation["goal_achieved"]) is not bool or type(evaluation["invariants_hold"]) is not bool:
        raise ConfigurationError("Оценщик должен вернуть булевы результаты цели и инвариантов")
    if not isinstance(evaluation["checks"], list):
        raise ConfigurationError("evaluation.checks: ожидается список")
    ids = set()
    for check in evaluation["checks"]:
        require_keys(check, {"id", "passed", "message", "evidence_refs"}, "evaluation check")
        require_text(check["id"], "check.id")
        if type(check["passed"]) is not bool or not isinstance(check["message"], str):
            raise ConfigurationError("evaluation check: неверный тип результата")
        require_string_list(check["evidence_refs"], "check.evidence_refs")
        if check["id"] in ids:
            raise ConfigurationError("evaluation check: повтор идентификатора")
        ids.add(check["id"])
    if ids != {check["id"] for check in scenario["evaluation"]["checks"]}:
        raise ConfigurationError("Оценщик должен вернуть все объявленные проверки")
    if evaluation["goal_achieved"] and evaluation["invariants_hold"] and not all(c["passed"] for c in evaluation["checks"]):
        raise ConfigurationError("Оценщик объявил успех при проваленной проверке")


class Runner:
    def __init__(self, adapter: EnvironmentAdapter, controller: Controller, evaluator: Evaluator,
                 *, run_id: str, clock: Callable[[], float] = time.monotonic):
        self.adapter, self.controller, self.evaluator = adapter, controller, evaluator
        self.run_id = require_uuid(run_id, "run_id")
        self.clock = clock
        self._used = False

    def run(self, scenario: dict, scenario_sha256: str, output_dir: Path,
            seed: int | None = None) -> dict:
        if self._used:
            raise ConfigurationError("Каждому run нужен новый Runner и новые компоненты")
        scenario = deepcopy(scenario)
        validate_scenario(scenario)
        if not isinstance(scenario_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", scenario_sha256):
            raise ConfigurationError("scenario_sha256: ожидается SHA256 исходных байтов")
        if seed is not None and type(seed) is not int:
            raise ConfigurationError("seed: ожидается целое число или null")
        self.adapter.validate(deepcopy(scenario))
        self.evaluator.validate(deepcopy(scenario))
        capabilities = deepcopy(self.adapter.capabilities())
        _validate_capabilities(capabilities, scenario)
        controller_kind = self.controller.kind
        if controller_kind not in ("scripted", "llm"):
            raise ConfigurationError("Поддерживаются только controller.kind scripted и llm")
        capabilities["action_schemas"] = {
            name: schema for name, schema in capabilities["action_schemas"].items()
            if name in scenario["allowed_actions"]
        }
        controller_metadata = {}
        if controller_kind == "llm":
            for method in ("prepare", "bind_model_budget", "describe"):
                if not callable(getattr(self.controller, method, None)):
                    raise ConfigurationError("LLM controller должен поддерживать bounded protocol")
            self.controller.prepare(deepcopy(capabilities))
            controller_metadata = deepcopy(self.controller.describe())
            require_object(controller_metadata, "controller metadata")
        started = self.clock()
        budgets = scenario["budgets"]
        bind_deadline = getattr(self.adapter, "bind_deadline", None)
        if bind_deadline is not None:
            bind_deadline(started + budgets["max_seconds"], self.clock)
        model_budget = ModelCallBudget(budgets["max_model_calls"], started + budgets["max_seconds"], self.clock)
        if controller_kind == "llm":
            self.controller.bind_model_budget(model_budget)
        output = Path(output_dir)
        prepare_output(output)
        sink = EventSink(output / "events.jsonl", self.run_id, scenario["environment_id"], controller_kind)
        self._used = True
        actor_id = scenario["actor_id"]
        expired = False
        attempts, succeeded = 0, 0
        history: list[dict] = []
        observation: dict | None = None
        observation_event: str | None = None
        snapshot: dict | None = None
        evaluation: dict | None = None
        plan_signature: list | None = None
        plan_event: str | None = None
        phase = "adapter_error"
        limitations = [
            ("Использован scripted-контроллер; обращений к языковой модели нет."
             if controller_kind == "scripted" else
             "LLM использует явную конфигурацию provider; стоимость неизвестна без источника pricing."),
            "Синхронный цикл обнаруживает deadline после возврата вызова и не прерывает зависший Python-код.",
        ]

        def deadline_expired() -> bool:
            nonlocal expired
            expired = expired or self.clock() - started >= budgets["max_seconds"]
            return expired

        def external(call, *args, final_inspection: bool = False):
            # Проверка до и после вызова; после deadline допускается только итоговое
            # чтение/оценка уже исполненной операции, новые решения/действия запрещены.
            if deadline_expired() and not final_inspection:
                raise _DeadlineExpired
            value = call(*args)
            deadline_expired()
            return value

        def inspect_state(current_observation: dict, parent: str) -> None:
            nonlocal observation, observation_event, phase
            phase = "adapter_error"
            observation = deepcopy(current_observation)
            validate_observation(observation, actor_id)
            observation_event = sink.emit("observation.received", {"observation": observation},
                                          actor_id=actor_id, parent=parent)
            refresh_evaluation()

        def refresh_evaluation() -> None:
            nonlocal snapshot, evaluation, phase
            phase = "adapter_error"
            snapshot = evaluation = None
            snapshot = deepcopy(external(self.adapter.evaluation_snapshot, final_inspection=True))
            require_object(snapshot, "evaluation snapshot")
            evaluation = deepcopy(external(self.evaluator.evaluate, self.run_id, deepcopy(snapshot), deepcopy(scenario),
                                            final_inspection=True))
            _validate_evaluation(evaluation, scenario)

        def terminal_state() -> tuple[str, str] | None:
            if evaluation is not None and not evaluation["invariants_hold"]:
                return "invariant_violation", "invalid_state"
            if deadline_expired():
                return "budget_exceeded", "time_budget"
            if evaluation is not None and evaluation["goal_achieved"]:
                return "success", "goal_reached"
            if attempts >= budgets["max_actions"]:
                return "budget_exceeded", "action_budget"
            return None

        outcome, reason = "error", "adapter_error"
        try:
            start_event = sink.emit("run.started", {
                "scenario_id": scenario["scenario_id"], "scenario_version": scenario["scenario_version"],
                "scenario_sha256": scenario_sha256, "core_version": __version__,
                "adapter_version": capabilities["adapter_version"], "seed": seed,
                "budgets": budgets, "controlled_perturbations": [p["id"] for p in scenario["perturbations"]],
                **({"controller": controller_metadata} if controller_kind == "llm" else {}),
            })
            try:
                initial = external(self.adapter.reset, deepcopy(scenario), seed)
                inspect_state(initial, start_event)
                while True:
                    terminal = terminal_state()
                    if terminal is not None:
                        outcome, reason = terminal
                        break
                    phase = "controller_error"
                    decision = external(self.controller.decide, deepcopy(scenario["goal"]),
                                        deepcopy(observation), deepcopy(capabilities), deepcopy(history))
                    validate_decision(decision)
                    if deadline_expired():
                        outcome, reason = "budget_exceeded", "time_budget"
                        break
                    # Обычный переход active -> succeeded не объявляется новой ветвью.
                    signature = [(item["id"], item["label"], item["status"] == "cancelled") for item in decision["plan"]]
                    if plan_signature is None or signature != plan_signature:
                        payload = {"plan": decision["plan"], "reason": decision["reason"],
                                   "observation_event_id": observation_event}
                        event_type = "plan.created"
                        if plan_event is not None:
                            payload["previous_plan_event_id"] = plan_event
                            event_type = "plan.revised"
                        plan_event = sink.emit(event_type, payload, actor_id=actor_id, parent=observation_event)
                        plan_signature = signature
                    if decision["kind"] == "stop":
                        refresh_evaluation()
                        outcome, reason = terminal_state() or ("incomplete", "controller_stopped")
                        break
                    if deadline_expired():
                        outcome, reason = "budget_exceeded", "time_budget"
                        break
                    request = {
                        "schema_version": "1.0", "action_id": str(uuid4()), "idempotency_key": str(uuid4()),
                        "name": decision["name"], "arguments": deepcopy(decision["arguments"]),
                        "expected_revision": observation["revision"],
                    }
                    validate_action(request)
                    command_event = sink.emit("action.started", {
                        "action": request, "observation_event_id": observation_event,
                    }, actor_id=actor_id, parent=plan_event or observation_event)
                    attempts += 1
                    phase = "adapter_error"
                    if request["name"] not in capabilities["action_schemas"]:
                        result = {
                            "schema_version": "1.0", "action_id": request["action_id"],
                            "admission": "rejected", "status": "rejected", "code": "invalid_action",
                            "message": "Действие отсутствует в разрешённых capabilities", "state_revision": observation["revision"],
                            "duplicate": False, "evidence_refs": [],
                        }
                    else:
                        try:
                            result = external(self.adapter.act, actor_id, deepcopy(request))
                        except (_DeadlineExpired, RunDeadlineExceeded):
                            result = {
                                "schema_version": "1.0", "action_id": request["action_id"],
                                "admission": "rejected", "status": "rejected", "code": "time_budget",
                                "message": "Deadline истёк до отправки команды среде",
                                "state_revision": observation["revision"], "duplicate": False, "evidence_refs": [],
                            }
                    validate_result(result, request["action_id"])
                    result = deepcopy(result)
                    sink.validate_evidence(result["evidence_refs"])
                    if result["status"] == "succeeded":
                        succeeded += 1
                    result_event = sink.emit(
                        "action.finished" if result["status"] == "succeeded" else "action.failed",
                        {"result": result}, actor_id=actor_id, parent=command_event,
                        evidence_refs=result["evidence_refs"],
                    )
                    history.append({"observation": deepcopy(observation), "action": deepcopy(request), "result": deepcopy(result)})
                    updated = external(self.adapter.observe, actor_id, final_inspection=True)
                    inspect_state(updated, result_event)
            except (_DeadlineExpired, RunDeadlineExceeded, ModelDeadlineExceeded):
                outcome, reason = "budget_exceeded", "time_budget"
            except ModelBudgetExceeded:
                outcome, reason = "budget_exceeded", "model_budget"
            except ArtifactError:
                raise
            except Exception as error:
                outcome, reason = "error", phase
                if isinstance(error, ControllerFailure):
                    limitations.append(f"Контроллер остановлен: {error.safe_code}.")
                else:
                    limitations.append(f"Внешний компонент завершился исключением {type(error).__name__}; исход не подменён успехом.")
                # Упавший act мог изменить среду. Окончательный снимок читается заново;
                # старый снимок не выдаётся за состояние после неуспешного вызова.
                try:
                    snapshot = deepcopy(self.adapter.evaluation_snapshot())
                    evaluation = deepcopy(self.evaluator.evaluate(self.run_id, deepcopy(snapshot), deepcopy(scenario)))
                    _validate_evaluation(evaluation, scenario)
                except Exception:
                    snapshot, evaluation = None, None
                    limitations.append("Финальное состояние не удалось независимо прочитать и проверить.")

            checks = deepcopy(evaluation["checks"]) if evaluation is not None else []
            if snapshot is not None:
                write_json(output / "state.json", snapshot)
                for check in checks:
                    if not check["evidence_refs"]:
                        check["evidence_refs"] = ["state.json"]
            try:
                for check in checks:
                    sink.validate_evidence(check["evidence_refs"])
            except ConfigurationError:
                outcome, reason, checks = "error", "adapter_error", []
                limitations.append("Свидетельства оценщика не прошли проверку; его проверки не включены в результат.")
            for check in checks:
                sink.emit("check.passed" if check["passed"] else "check.failed", {
                    "check_id": check["id"], "passed": check["passed"], "message": check["message"],
                    "evidence_refs": check["evidence_refs"],
                }, parent=observation_event or sink.last_id, evidence_refs=check["evidence_refs"])
            duration = max(0.0, self.clock() - started)
            summary = {
                "outcome": outcome, "reason": reason, "actions_attempted": attempts,
                "actions_succeeded": succeeded, "duration_seconds": duration,
                "model_calls": model_budget.calls, "tokens": model_budget.tokens, "cost": None,
            }
            sink.emit("run.finished", summary, parent=sink.last_id)
            report = {
                "schema_version": "1.0", "run_id": self.run_id,
                "scenario_id": scenario["scenario_id"], "scenario_version": scenario["scenario_version"],
                "scenario_sha256": scenario_sha256, "core_version": __version__,
                "environment_id": scenario["environment_id"], "adapter_version": capabilities["adapter_version"],
                "controller_kind": controller_kind, "provenance": "actual", "seed": seed,
                **summary, "checks": checks,
                "artifacts": {"events": "events.jsonl", "report": "report.json"},
                "limitations": limitations,
                "controlled_perturbations": [p["id"] for p in scenario["perturbations"]],
            }
            write_json(output / "report.json", report)
            return report
        finally:
            sink.close()
