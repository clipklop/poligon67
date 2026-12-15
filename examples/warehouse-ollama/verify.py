"""Проверка сохранённой серии #11 без запуска модели и команд среде."""

import hashlib
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, FormatChecker

from poligon67.adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from poligon67.controllers.llm import decision_schema
from poligon67.validation import validate_arguments

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class LocalSeries(unittest.TestCase):
    def test_screenshots(self):
        browser = read(HERE / "manifest.json")["browser_acceptance"]
        events = [json.loads(line) for line in (HERE / "llm-67/events.jsonl").read_bytes().splitlines()]
        self.assertEqual(browser["run_id"], events[0]["run_id"])
        self.assertEqual(browser["cursor_sequence"], events[-1]["sequence"])
        self.assertEqual({shot["viewport_px"][0] for shot in browser["screenshots"]}, {390, 1440})
        for shot in browser["screenshots"]:
            with self.subTest(file=shot["file"]):
                self.assertEqual(digest(HERE / shot["file"]), shot["sha256"])
                event = events[shot["selected_sequence"] - 1]
                self.assertEqual(event["event_id"], shot["event_id"])

    def test_artifacts(self):
        manifest = read(HERE / "manifest.json")
        schemas = {
            path.name.removesuffix(".schema.json"): Draft202012Validator(read(path), format_checker=FormatChecker())
            for path in (ROOT / "contracts").glob("*.schema.json")
        }
        source = ROOT / "scenarios/warehouse-transfer-llm.json"
        scenario = read(source)
        schemas["scenario"].validate(scenario)
        self.assertEqual(digest(source), manifest["scenario"]["sha256"])
        self.assertEqual(scenario["budgets"], manifest["scenario"]["budgets"])
        runs = manifest["runs"]
        self.assertCountEqual([row["directory"] for row in runs],
                              [f"{kind}-{seed}" for seed in (67, 68, 69) for kind in ("llm", "scripted")])
        self.assertEqual(len({row["run_id"] for row in runs}), 6)

        capabilities = WarehouseAdapter(runs[0]["run_id"]).capabilities()
        allowed = {name: capabilities["action_schemas"][name] for name in scenario["allowed_actions"]}
        schema = decision_schema(allowed)
        probe = read(HERE / "probe.json")
        self.assertEqual(probe["schema_sha256"], hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest())
        Draft202012Validator(schema).validate({"decision": probe["decision"]})
        self.assertEqual(probe["after"]["digest"], manifest["model"]["digest"])

        for row in runs:
            with self.subTest(run=row["directory"]):
                folder = HERE / row["directory"]
                for name in ("events.jsonl", "report.json", "state.json"):
                    self.assertEqual(digest(folder / name), row["sha256"][name])
                report, state = read(folder / "report.json"), read(folder / "state.json")
                schemas["report"].validate(report)
                for key in ("run_id", "controller_kind", "seed"):
                    self.assertEqual(report[key], row[key])
                self.assertEqual(report["scenario_sha256"], digest(source))
                self.assertEqual((row["exit_code"], report["outcome"], report["reason"]), (0, "success", "goal_reached"))
                self.assertEqual(report["model_calls"], 2 if row["controller_kind"] == "llm" else 0)
                if row["controller_kind"] == "llm":
                    self.assertGreater(report["tokens"], 0)
                else:
                    self.assertIsNone(report["tokens"])
                self.assertIsNone(report["cost"])
                events = [json.loads(line) for line in (folder / "events.jsonl").read_bytes().splitlines()]
                start = events[0]["payload"]
                self.assertEqual(start["budgets"], scenario["budgets"])
                self.assertEqual(start["scenario_sha256"], report["scenario_sha256"])
                if row["controller_kind"] == "llm":
                    self.assertEqual(start["controller"]["model"], manifest["model"]["name"])
                self.assertEqual(events[-1]["type"], "run.finished")
                for key, value in events[-1]["payload"].items():
                    self.assertEqual(value, report[key])
                seen = set()
                observations, commands, results = [], [], []
                for i, event in enumerate(events, 1):
                    schemas["event"].validate(event)
                    self.assertEqual(event["sequence"], i)
                    self.assertEqual(event["run_id"], row["run_id"])
                    self.assertEqual(event["provenance"], "actual")
                    self.assertEqual(event["source"]["controller_kind"], row["controller_kind"])
                    self.assertIn(event["parent_event_id"], seen if i > 1 else {None})
                    self.assertNotIn(event["event_id"], seen)
                    seen.add(event["event_id"])
                    payload = event["payload"]
                    if event["type"] == "observation.received":
                        schemas["observation"].validate(payload["observation"])
                        observations.append(payload["observation"])
                    elif event["type"] == "action.started":
                        action = payload["action"]
                        schemas["action"].validate(action)
                        validate_arguments(action["arguments"], allowed[action["name"]])
                        self.assertEqual(action["expected_revision"], observations[-1]["revision"])
                        commands.append(action)
                    elif event["type"] in ("action.finished", "action.failed"):
                        result = payload["result"]
                        schemas["action-result"].validate(result)
                        self.assertEqual(result["action_id"], commands[-1]["action_id"])
                        self.assertEqual((result["admission"], result["status"]), ("accepted", "succeeded"))
                        results.append(result)
                self.assertEqual([cmd["name"] for cmd in commands], ["pickup", "place"])
                self.assertEqual(commands[-1]["arguments"]["cell_id"], "B")
                self.assertEqual([r["state_revision"] for r in results], [1, 2])
                self.assertEqual([o["revision"] for o in observations], [0, 1, 2])
                self.assertEqual(observations[0]["data"], scenario["setup"])
                self.assertEqual(observations[1]["data"]["cells"], {"A": "foreign-cargo-1", "B": None})
                self.assertEqual(observations[1]["data"]["holding"], "parcel-1")
                self.assertEqual(observations[-1]["data"], {k: state[k] for k in scenario["setup"]})
                evaluation = WarehouseEvaluator().evaluate(row["run_id"], state, scenario)
                self.assertTrue(evaluation["goal_achieved"] and evaluation["invariants_hold"])
                self.assertEqual([(c["id"], c["passed"]) for c in evaluation["checks"]],
                                 [(c["id"], c["passed"]) for c in report["checks"]])


if __name__ == "__main__":
    unittest.main()
