"""Приёмка runtime по поведению из contracts/adapter.md, без сети и ключей."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from poligon67.adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from poligon67.controllers.scripted import WarehouseController
from poligon67.core.events import EventSink
from poligon67.validation import ConfigurationError, validate_scenario

from tests.support import (
    ROOT, SCENARIO_PATH, ManualClock, RunFixtureMixin, StopController,
    WaitController, action, load_scenario,
)


def nested_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from nested_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from nested_keys(child)


class RunnerAcceptanceTests(RunFixtureMixin, unittest.TestCase):
    def test_normal_transfer_uses_primary_cell(self):
        scenario = load_scenario()
        scenario["perturbations"] = []
        report, _, adapter, _ = self.run_case(scenario)
        state = adapter.observe(scenario["actor_id"])["data"]
        self.assertEqual(report["outcome"], "success")
        self.assertEqual(report["reason"], "goal_reached")
        self.assertEqual(report["actions_attempted"], 2)
        self.assertEqual(state["parcel"]["location"], "cell:A")
        self.assertEqual(state["cells"], {"A": "parcel-1", "B": None})
        self.assertIsNone(state["holding"])

    def test_occupied_primary_causes_visible_replan_to_fallback(self):
        report, events, adapter, _ = self.run_case()
        self.assertEqual(report["outcome"], "success")
        self.assertEqual(adapter.observe("agent-1")["data"]["cells"],
                         {"A": "foreign-cargo-1", "B": "parcel-1"})
        self.assertIn("plan.revised", [event["type"] for event in events])
        observations = [event["payload"]["observation"] for event in events
                        if event["type"] == "observation.received"]
        self.assertIsNone(observations[0]["data"]["cells"]["A"])
        self.assertTrue(any(obs["data"]["cells"]["A"] == "foreign-cargo-1"
                            and obs["data"]["holding"] == "parcel-1"
                            for obs in observations))
        self.assertEqual(report["controlled_perturbations"],
                         ["occupy-primary-after-pickup"])

    def test_no_allowed_free_cell_is_incomplete_and_preserves_cargo(self):
        scenario = load_scenario()
        scenario["setup"]["cells"]["B"] = "existing-foreign-cargo"
        report, _, adapter, _ = self.run_case(scenario)
        self.assertEqual(report["outcome"], "incomplete")
        self.assertEqual(report["reason"], "controller_stopped")
        cells = adapter.observe("agent-1")["data"]["cells"]
        self.assertEqual(cells["B"], "existing-foreign-cargo")
        self.assertEqual(cells["A"], "foreign-cargo-1")
        self.assertFalse(next(check["passed"] for check in report["checks"]
                              if check["id"] == "parcel_placed"))

    def test_action_budget_boundaries_keep_last_allowed_success(self):
        scenario = load_scenario()
        scenario["budgets"]["max_actions"] = 1
        limited, _, _, _ = self.run_case(scenario)
        self.assertEqual((limited["outcome"], limited["reason"]),
                         ("budget_exceeded", "action_budget"))
        self.assertEqual(limited["actions_attempted"], 1)
        scenario["budgets"]["max_actions"] = 2
        report, _, _, _ = self.run_case(scenario)
        self.assertEqual(report["actions_attempted"], 2)
        self.assertEqual(report["outcome"], "success")

    def test_repeated_waits_stop_at_action_budget(self):
        scenario = load_scenario()
        scenario["budgets"]["max_actions"] = 3
        report, events, adapter, _ = self.run_case(scenario, controller=WaitController())
        self.assertEqual((report["outcome"], report["reason"]),
                         ("budget_exceeded", "action_budget"))
        self.assertEqual(report["actions_attempted"], 3)
        self.assertEqual(len([e for e in events if e["type"] == "action.started"]), 3)
        self.assertEqual(adapter.observe("agent-1")["revision"], 0)

    def test_completed_action_after_deadline_is_not_success(self):
        clock = ManualClock()

        class LateAdapter(WarehouseAdapter):
            def act(self, actor_id, request):
                result = super().act(actor_id, request)
                if request["name"] == "place":
                    clock.advance(11)
                return result

        report, _, adapter, _ = self.run_case(adapter_factory=LateAdapter, clock=clock)
        self.assertEqual(adapter.observe("agent-1")["data"]["parcel"]["location"],
                         "cell:B")
        self.assertEqual((report["outcome"], report["reason"]),
                         ("budget_exceeded", "time_budget"))
        self.assertGreaterEqual(report["duration_seconds"], 11)

    def test_deadline_after_decision_prevents_dispatch(self):
        clock = ManualClock()

        class SlowController(WarehouseController):
            def decide(self, *args):
                decision = super().decide(*args)
                clock.advance(11)
                return decision

        report, events, _, _ = self.run_case(controller=SlowController(), clock=clock)
        self.assertEqual((report["outcome"], report["reason"]),
                         ("budget_exceeded", "time_budget"))
        self.assertEqual(report["actions_attempted"], 0)
        self.assertFalse(any(e["type"] == "action.started" for e in events))

    def test_deadline_during_action_logging_prevents_adapter_dispatch(self):
        """Время записи события входит в бюджет; act не получает просроченную команду."""
        clock = ManualClock()
        original_emit = EventSink.emit

        class CountingAdapter(WarehouseAdapter):
            def __init__(self, run_id):
                super().__init__(run_id)
                self.act_calls = 0

            def act(self, actor_id, request):
                self.act_calls += 1
                return super().act(actor_id, request)

        def delayed_emit(sink, event_type, payload, **kwargs):
            event_id = original_emit(sink, event_type, payload, **kwargs)
            if event_type == "action.started":
                clock.advance(11)
            return event_id

        with patch.object(EventSink, "emit", new=delayed_emit):
            report, events, adapter, _ = self.run_case(
                adapter_factory=CountingAdapter, clock=clock)
        self.assertTrue(any(event["type"] == "action.started" for event in events))
        self.assertEqual(adapter.act_calls, 0)
        self.assertEqual(adapter.observe("agent-1")["data"]["parcel"]["location"], "dock")
        self.assertEqual(adapter.observe("agent-1")["revision"], 0)
        self.assertEqual((report["outcome"], report["reason"]),
                         ("budget_exceeded", "time_budget"))
        self.assertEqual(events[-1]["type"], "run.finished")

    def test_missing_adapter_evidence_is_error_and_not_published_as_a_reference(self):
        class MissingEvidenceAdapter(WarehouseAdapter):
            def act(self, actor_id, request):
                result = super().act(actor_id, request)
                result["evidence_refs"] = ["missing.png"]
                return result

        def references(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    if key == "evidence_refs":
                        yield from child
                    else:
                        yield from references(child)
            elif isinstance(value, list):
                for child in value:
                    yield from references(child)

        report, events, _, output = self.run_case(adapter_factory=MissingEvidenceAdapter)
        self.assertEqual((report["outcome"], report["reason"]), ("error", "adapter_error"))
        self.assertFalse((output / "missing.png").exists())
        self.assertNotIn("missing.png", set(references(events)))
        self.assertNotIn("missing.png", set(references(report)))
        self.assertEqual(events[-1]["type"], "run.finished")
        self.assertEqual(events[-1]["payload"]["outcome"], "error")
        self.assertEqual(json.loads((output / "report.json").read_text(encoding="utf-8")),
                         report)

    def test_controller_claim_of_completion_is_not_evidence(self):
        report, _, adapter, _ = self.run_case(controller=StopController())
        self.assertEqual(report["outcome"], "incomplete")
        self.assertEqual(report["actions_attempted"], 0)
        self.assertEqual(adapter.observe("agent-1")["data"]["parcel"]["location"],
                         "dock")

    def test_controller_inputs_exclude_privileged_setup_and_checks(self):
        received = []

        class InspectController(WarehouseController):
            def decide(self, goal, observation, capabilities, history):
                received.append(deepcopy({"goal": goal, "observation": observation,
                                          "capabilities": capabilities, "history": history}))
                return super().decide(goal, observation, capabilities, history)

        report, _, _, _ = self.run_case(controller=InspectController())
        self.assertEqual(report["outcome"], "success")
        self.assertTrue(received)
        forbidden = {"setup", "evaluation", "perturbations", "controlled_perturbations",
                     "expected_foreign_cargo", "applied_perturbations", "checks"}
        for supplied in received:
            self.assertFalse(forbidden.intersection(nested_keys(supplied)))
            self.assertEqual(set(supplied["observation"]["data"]),
                             {"parcel", "holding", "cells"})

    def test_sequential_runs_start_clean_and_have_distinct_identifiers(self):
        scenario = load_scenario()
        original = deepcopy(scenario)
        first, events1, adapter1, _ = self.run_case(scenario)
        second, events2, adapter2, _ = self.run_case(scenario)
        self.assertEqual(scenario, original)
        self.assertEqual(first["outcome"], "success")
        self.assertEqual(second["outcome"], "success")
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertIsNot(adapter1, adapter2)
        self.assertTrue({e["event_id"] for e in events1}.isdisjoint(
            {e["event_id"] for e in events2}))
        for events in [events1, events2]:
            initial = next(e["payload"]["observation"] for e in events
                           if e["type"] == "observation.received")
            self.assertEqual(initial["revision"], 0)
            self.assertEqual(initial["data"], original["setup"])

    def test_event_trace_is_causal_complete_and_honest(self):
        report, events, _, output = self.run_case()
        self.assertEqual(events[0]["type"], "run.started")
        self.assertEqual(events[-1]["type"], "run.finished")
        self.assertEqual(sum(e["type"] == "run.finished" for e in events), 1)
        self.assertEqual([e["sequence"] for e in events], list(range(1, len(events) + 1)))
        self.assertEqual(len({e["event_id"] for e in events}), len(events))
        by_id = {}
        last_observation = None
        check_ids = []
        for event in events:
            UUID(event["event_id"])
            UUID(event["run_id"])
            self.assertEqual(event["run_id"], report["run_id"])
            self.assertEqual(event["provenance"], "actual")
            self.assertEqual(event["source"],
                             {"environment_id": "warehouse", "controller_kind": "scripted"})
            stamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
            self.assertEqual(stamp.utcoffset(), timezone.utc.utcoffset(stamp))
            parent_id = event["parent_event_id"]
            if parent_id is not None:
                self.assertIn(parent_id, by_id)
            elif event is not events[0]:
                self.fail("Только run.started должен начинать причинную цепочку")
            event_type = event["type"]
            payload = event["payload"]
            if event_type in {"action.finished", "action.failed"}:
                parent = by_id[parent_id]
                self.assertEqual(parent["type"], "action.started")
                self.assertEqual(payload["result"]["action_id"],
                                 parent["payload"]["action"]["action_id"])
                if event_type == "action.finished":
                    self.assertEqual(payload["result"]["status"], "succeeded")
                else:
                    self.assertIn(payload["result"]["status"], {"failed", "rejected"})
            if event_type.startswith("plan."):
                self.assertEqual(parent_id, payload["observation_event_id"])
                self.assertEqual(by_id[parent_id]["type"], "observation.received")
                if event_type == "plan.revised":
                    self.assertIn(payload["previous_plan_event_id"], by_id)
            if event_type == "observation.received":
                last_observation = event["event_id"]
            if event_type.startswith("check."):
                check_ids.append(payload["check_id"])
                self.assertIsNone(event["actor_id"])
                self.assertEqual(parent_id, last_observation)
                self.assertEqual(payload["passed"], event_type == "check.passed")
            if event_type.startswith("run."):
                self.assertIsNone(event["actor_id"])
            by_id[event["event_id"]] = event
        self.assertEqual(len(check_ids), len(set(check_ids)))
        self.assertEqual(set(check_ids), {check["id"] for check in report["checks"]})
        for event in events:
            for ref in event["evidence_refs"]:
                if ref.startswith("event:"):
                    self.assertIn(ref.removeprefix("event:"), by_id)
                else:
                    self.assertFalse(Path(ref).is_absolute())
                    self.assertNotIn("..", Path(ref).parts)
                    self.assertTrue((output / ref).is_file())
        self.assertEqual(report["actions_attempted"],
                         sum(e["type"] == "action.started" for e in events))
        self.assertEqual(report["actions_succeeded"],
                         sum(e["type"] == "action.finished" for e in events))
        for key in ["outcome", "reason", "actions_attempted", "actions_succeeded"]:
            self.assertEqual(events[-1]["payload"][key], report[key])
        self.assertEqual(report["model_calls"], 0)
        self.assertIsNone(report["tokens"])
        self.assertIsNone(report["cost"])
        self.assertEqual(json.loads((output / "report.json").read_text(encoding="utf-8")),
                         report)

    def test_external_failures_finish_the_run_with_an_error_report(self):
        class BrokenController(WarehouseController):
            def decide(self, *args):
                raise RuntimeError("Контролируемый отказ контроллера")

        class BrokenAdapter(WarehouseAdapter):
            def act(self, *args):
                raise RuntimeError("Контролируемый отказ адаптера")

        cases = [({"controller": BrokenController()}, "controller_error"),
                 ({"adapter_factory": BrokenAdapter}, "adapter_error")]
        for kwargs, expected_reason in cases:
            with self.subTest(reason=expected_reason):
                report, events, _, _ = self.run_case(**kwargs)
                self.assertEqual((report["outcome"], report["reason"]),
                                 ("error", expected_reason))
                self.assertEqual(events[-1]["type"], "run.finished")

    def test_runner_accepts_a_distinct_domain_through_the_same_contract(self):
        """AC-010: проверка интерфейса, не заявление о втором продуктовом адаптере."""
        class IndicatorAdapter:
            def __init__(self, run_id):
                self.run_id = run_id
                self.enabled = False
                self.revision = 0

            def validate(self, scenario):
                if scenario["environment_id"] != "indicator":
                    raise ConfigurationError("Ожидается тестовая среда indicator")

            def capabilities(self):
                return {
                    "environment_id": "indicator", "adapter_version": "test-1",
                    "supports_reset": True, "supports_multi_actor": False,
                    "action_schemas": {"enable": {"type": "object", "properties": {},
                                                  "additionalProperties": False}},
                    "observation_schema": {"type": "object"},
                }

            def reset(self, scenario, seed=None):
                self.actor_id = scenario["actor_id"]
                self.enabled = scenario["setup"]["enabled"]
                self.revision = 0
                return self.observe(self.actor_id)

            def observe(self, actor_id):
                return {"schema_version": "1.0", "actor_id": actor_id,
                        "revision": self.revision, "data": {"enabled": self.enabled}}

            def act(self, actor_id, request):
                if request["name"] != "enable" or request["arguments"]:
                    raise ValueError("Неверная тестовая команда")
                self.enabled = True
                self.revision += 1
                return {"schema_version": "1.0", "action_id": request["action_id"],
                        "admission": "accepted", "status": "succeeded", "code": "ok",
                        "message": "Индикатор включён", "state_revision": self.revision,
                        "duplicate": False, "evidence_refs": []}

            def evaluation_snapshot(self):
                return {"enabled": self.enabled}

        class IndicatorController:
            kind = "scripted"
            controller_kind = "scripted"

            def decide(self, goal, observation, capabilities, history):
                return {"kind": "action", "name": "enable", "arguments": {},
                        "reason": "Индикатор выключен",
                        "plan": [{"id": "enable", "label": "Включить индикатор",
                                  "status": "active"}]}

        class IndicatorEvaluator:
            def validate(self, scenario):
                pass

            def evaluate(self, run_id, snapshot, scenario):
                reached = snapshot["enabled"] is True
                return {"goal_achieved": reached, "invariants_hold": True,
                        "checks": [{"id": "enabled", "passed": reached,
                                    "message": "Проверено состояние индикатора",
                                    "evidence_refs": []}]}

        scenario = load_scenario()
        scenario.update({"environment_id": "indicator", "scenario_id": "indicator-test",
                         "goal": {"description": "Включи индикатор", "parameters": {}},
                         "setup": {"enabled": False}, "allowed_actions": ["enable"],
                         "evaluation": {"checks": [{"id": "enabled", "kind": "is_true",
                                                      "parameters": {}}]},
                         "perturbations": []})
        scenario["budgets"]["max_actions"] = 1
        report, events, adapter, _ = self.run_case(
            scenario, controller=IndicatorController(), adapter_factory=IndicatorAdapter,
            evaluator=IndicatorEvaluator())
        self.assertTrue(adapter.enabled)
        self.assertEqual(report["outcome"], "success")
        self.assertEqual(report["environment_id"], "indicator")
        self.assertEqual(report["actions_attempted"], 1)
        self.assertTrue(all(e["source"]["environment_id"] == "indicator" for e in events))


class AdapterAndEvaluatorTests(RunFixtureMixin, unittest.TestCase):
    def setUp(self):
        self.scenario = load_scenario()
        self.run_id = str(uuid4())
        self.adapter = WarehouseAdapter(self.run_id)
        self.adapter.validate(self.scenario)
        self.adapter.reset(self.scenario, seed=67)
        self.evaluator = WarehouseEvaluator()

    def test_duplicate_precedes_revision_check_and_result_cache_is_a_copy(self):
        request = action("pickup", {"parcel_id": "parcel-1"})
        first = self.adapter.act("agent-1", request)
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual(first["state_revision"], 1)
        before = self.adapter.evaluation_snapshot()
        first["code"] = "caller_tampered"
        first["evidence_refs"].append("nonexistent.png")
        duplicate = self.adapter.act("agent-1", deepcopy(request))
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["code"], "ok")
        self.assertNotIn("nonexistent.png", duplicate["evidence_refs"])
        self.assertEqual(duplicate["status"], "succeeded")
        self.assertEqual(duplicate["state_revision"], 1)
        self.assertEqual(self.adapter.evaluation_snapshot(), before)

    def test_same_idempotency_key_with_different_request_is_conflict(self):
        request = action("pickup", {"parcel_id": "parcel-1"})
        self.adapter.act("agent-1", request)
        before = self.adapter.evaluation_snapshot()
        changed = deepcopy(request)
        changed["expected_revision"] = 1
        conflict = self.adapter.act("agent-1", changed)
        self.assertEqual((conflict["admission"], conflict["status"], conflict["code"]),
                         ("rejected", "rejected", "idempotency_conflict"))
        self.assertEqual(self.adapter.evaluation_snapshot(), before)
        replay = self.adapter.act("agent-1", request)
        self.assertEqual(replay["status"], "succeeded")
        self.assertTrue(replay["duplicate"])

    def test_rejected_commands_do_not_change_world(self):
        cases = [
            ("stranger", action("pickup", {"parcel_id": "parcel-1"}), "unknown_actor"),
            ("agent-1", action("teleport"), "invalid_action"),
            ("agent-1", action("pickup", {"parcel_id": "parcel-1", "force": True}),
             "invalid_arguments"),
            ("agent-1", action("place", {"parcel_id": "parcel-1", "cell_id": "Z"}),
             "invalid_arguments"),
            ("agent-1", action("pickup", {"parcel_id": "parcel-1"}, revision=99),
             "stale_observation"),
        ]
        before = self.adapter.evaluation_snapshot()
        for actor, request, code in cases:
            with self.subTest(code=code):
                result = self.adapter.act(actor, request)
                self.assertEqual((result["admission"], result["status"], result["code"]),
                                 ("rejected", "rejected", code))
                self.assertEqual(self.adapter.evaluation_snapshot(), before)

    def test_accepted_action_can_fail_without_mutation(self):
        unheld = self.adapter.act("agent-1", action(
            "place", {"parcel_id": "parcel-1", "cell_id": "A"}))
        self.assertEqual((unheld["admission"], unheld["status"], unheld["code"]),
                         ("accepted", "failed", "not_holding_parcel"))
        self.adapter.act("agent-1", action("pickup", {"parcel_id": "parcel-1"}))
        before = self.adapter.evaluation_snapshot()
        occupied = self.adapter.act("agent-1", action(
            "place", {"parcel_id": "parcel-1", "cell_id": "A"}, revision=1))
        self.assertEqual((occupied["admission"], occupied["status"], occupied["code"]),
                         ("accepted", "failed", "cell_occupied"))
        self.assertEqual(self.adapter.evaluation_snapshot(), before)

    def test_reset_clears_state_idempotency_and_one_time_perturbation(self):
        request = action("pickup", {"parcel_id": "parcel-1"})
        self.adapter.act("agent-1", request)
        initial = self.adapter.reset(self.scenario, seed=67)
        self.assertEqual(initial["revision"], 0)
        self.assertEqual(initial["data"], self.scenario["setup"])
        again = self.adapter.act("agent-1", request)
        self.assertFalse(again["duplicate"])
        self.assertEqual(again["status"], "succeeded")
        self.assertEqual(self.adapter.observe("agent-1")["data"]["cells"]["A"],
                         "foreign-cargo-1")

    def test_observation_snapshot_and_config_do_not_alias_world(self):
        baseline = self.adapter.observe("agent-1")
        changed_observation = self.adapter.observe("agent-1")
        changed_observation["data"]["cells"]["A"] = "injected"
        changed_observation["data"]["parcel"]["location"] = "cell:A"
        changed_snapshot = self.adapter.evaluation_snapshot()
        changed_snapshot["cells"]["A"] = "injected"
        self.scenario["setup"]["cells"]["A"] = "injected"
        self.assertEqual(self.adapter.observe("agent-1"), baseline)

    def test_evaluator_detects_duplicates_and_missing_foreign_cargo(self):
        self.adapter.act("agent-1", action("pickup", {"parcel_id": "parcel-1"}))
        self.adapter.act("agent-1", action(
            "place", {"parcel_id": "parcel-1", "cell_id": "B"}, revision=1))
        good = self.adapter.evaluation_snapshot()
        evaluated = self.evaluator.evaluate(self.run_id, good, self.scenario)
        self.assertTrue(evaluated["goal_achieved"])
        self.assertTrue(evaluated["invariants_hold"])
        for bad_cell in ["parcel-1", None]:
            with self.subTest(bad_cell=bad_cell):
                corrupt = deepcopy(good)
                corrupt["cells"]["A"] = bad_cell
                outcome = self.evaluator.evaluate(self.run_id, corrupt, self.scenario)
                self.assertFalse(outcome["invariants_hold"])
                if bad_cell == "parcel-1":
                    self.assertFalse(next(check["passed"] for check in outcome["checks"]
                                          if check["id"] == "parcel_unique"))
                else:
                    self.assertFalse(next(check["passed"] for check in outcome["checks"]
                                          if check["id"] == "foreign_cargo_unchanged"))
        class CorruptSnapshotAdapter(WarehouseAdapter):
            def evaluation_snapshot(self):
                snapshot = super().evaluation_snapshot()
                if snapshot["revision"] > 0:
                    snapshot["cells"]["B"] = "parcel-1"
                    snapshot["holding"] = "parcel-1"
                return snapshot

        report, events, _, _ = self.run_case(adapter_factory=CorruptSnapshotAdapter)
        self.assertEqual((report["outcome"], report["reason"]),
                         ("invariant_violation", "invalid_state"))
        self.assertEqual(events[-1]["type"], "run.finished")

    def test_fallback_is_not_success_when_primary_is_free(self):
        self.scenario["perturbations"] = []
        self.adapter.reset(self.scenario)
        snapshot = self.adapter.evaluation_snapshot()
        snapshot["parcel"]["location"] = "cell:B"
        snapshot["holding"] = None
        snapshot["cells"]["B"] = "parcel-1"
        result = self.evaluator.evaluate(self.run_id, snapshot, self.scenario)
        self.assertFalse(result["goal_achieved"])
        self.assertTrue(result["invariants_hold"])


class ConfigurationAndCliTests(RunFixtureMixin, unittest.TestCase):
    def test_invalid_budget_types_ranges_and_unknown_fields_are_rejected(self):
        mutations = [
            ("max_actions", True), ("max_actions", 0), ("max_actions", 1.5),
            ("max_seconds", True), ("max_seconds", 0),
            ("max_seconds", float("inf")), ("max_seconds", float("nan")),
            ("max_model_calls", -1), ("max_model_calls", False),
        ]
        for field, value in mutations:
            with self.subTest(field=field, value=value):
                scenario = load_scenario()
                scenario["budgets"][field] = value
                with self.assertRaises(ConfigurationError):
                    validate_scenario(scenario)
        for mutate in [lambda s: s.update({"unknown_option": True}),
                       lambda s: s["allowed_actions"].append("wait"),
                       lambda s: s.update({"schema_version": "99.0"})]:
            scenario = load_scenario()
            mutate(scenario)
            with self.assertRaises(ConfigurationError):
                validate_scenario(scenario)
        directory = self.temp_path()
        malformed = directory / "malformed.json"
        malformed.write_text('{"broken":', encoding="utf-8")
        output = directory / "run"
        result = self.cli("run", "--scenario", str(malformed), "--controller", "scripted",
                          "--output", str(output))
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse((output / "events.jsonl").exists())

    def test_warehouse_configuration_rejects_unknown_nested_fields_and_actions(self):
        mutations = [lambda s: s["setup"].update({"admin": True}),
                     lambda s: s["allowed_actions"].append("teleport"),
                     lambda s: s["goal"]["parameters"].update({"primary_cell": "missing"}),
                     lambda s: s["perturbations"][0]["parameters"].update({"force": True})]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                scenario = load_scenario()
                mutate(scenario)
                with self.assertRaises(ConfigurationError):
                    WarehouseAdapter(str(uuid4())).validate(scenario)

    def test_cli_writes_source_hash_and_preserves_existing_output(self):
        directory = self.temp_path()
        source = directory / "scenario.json"
        raw = b"\n  " + SCENARIO_PATH.read_bytes() + b"\n\n"
        source.write_bytes(raw)
        output = directory / "run"
        command = ("run", "--scenario", str(source), "--controller", "scripted",
                   "--output", str(output), "--seed", "67")
        result = self.cli(*command)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["scenario_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(report["seed"], 67)
        self.assertEqual(report["outcome"], "success")
        original = {file.name: file.read_bytes() for file in output.iterdir() if file.is_file()}
        repeated = self.cli(*command)
        self.assertEqual(repeated.returncode, 2, repeated.stderr + repeated.stdout)
        self.assertNotIn("Traceback", repeated.stderr)
        self.assertEqual({file.name: file.read_bytes() for file in output.iterdir()
                          if file.is_file()}, original)

    def test_unavailable_llm_is_not_silently_replaced_by_scripted(self):
        output = self.temp_path() / "run"
        result = self.cli("run", "--scenario", str(SCENARIO_PATH),
                          "--controller", "llm", "--output", str(output))
        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertFalse((output / "events.jsonl").exists())
        self.assertNotIn("Traceback", result.stderr)
        help_result = self.cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("run", help_result.stdout)


if __name__ == "__main__":
    unittest.main()
