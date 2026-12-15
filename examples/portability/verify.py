"""Офлайн-проверка опубликованной серии mvp-01. Модель и Studio не вызываются."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from poligon67.adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from poligon67.validation import validate_arguments

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Series(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.freeze = read(HERE / "freeze.json")
        cls.index = read(HERE / "manifest.json")
        cls.schemas = {p.name.split(".")[0]: Draft202012Validator(read(p), format_checker=FormatChecker())
                       for p in (ROOT / "contracts").glob("*.schema.json")}

    def test_protocol(self):
        protocol = self.freeze
        self.assertEqual(self.index["freeze_sha256"], digest(HERE / "freeze.json"))
        self.assertEqual(protocol["series"], self.index["series"])
        self.assertEqual(protocol["source_sha"], "5e0f53983aafb0458150476e0bd568f29ca69505")
        self.assertFalse(protocol["dirty"])
        self.assertEqual(protocol["model"]["name"], protocol["config"]["P67_LLM_MODEL"])
        self.assertFalse(any(protocol["model"]["remote_fields_set"].values()))
        self.assertEqual(digest(ROOT / protocol["studio"]["manifest"]), protocol["studio"]["sha256"])
        for env, profile in protocol["profiles"].items():
            path = ROOT / profile["scenario"]
            self.assertEqual(digest(path), profile["sha256"])
            scenario = read(path)
            self.schemas["scenario"].validate(scenario)
            self.assertEqual(scenario["environment_id"], env)
            self.assertEqual(scenario["budgets"], profile["budgets"])
            self.assertEqual(scenario["allowed_actions"], profile["allowed_actions"])
        expected = [f"{env}-{kind}-{seed}" for env in ["warehouse", "gsa67"]
                    for seed in range(67, 70) for kind in ["scripted", "llm"]]
        self.assertEqual([s["slot"] for s in protocol["slots"]], expected)
        rows = self.index["attempts"]
        self.assertEqual([r["slot"] for r in rows], expected)
        self.assertEqual(len({r["run_id"] for r in rows if r["run_id"]}), 6)
        for slot, row in zip(protocol["slots"], rows):
            self.assertEqual(slot, {k: row[k] for k in slot})
            self.assertEqual(row["phase"], "evaluation")
            self.assertEqual(row["source_sha"], protocol["source_sha"])
            self.assertEqual(row["head"], "9f4ec1a7a99e7f8e9c92763eb2b96e99eca4fe66")
            self.assertFalse(row["dirty"])
            self.assertEqual(row["freeze_sha256"], self.index["freeze_sha256"])
            if row["environment_id"] == "gsa67":
                self.assertFalse(row["eligible"])
                self.assertEqual(row["outcome"], "not_run")
                self.assertEqual(row["reason"], protocol["studio"]["blocker"])
                self.assertFalse(row["files"])
                for key in ("run_id", "provenance", "attempt_id", "exit_code", "actions_attempted",
                            "actions_succeeded", "duration_seconds", "tokens", "model_calls", "cost", "checks"):
                    self.assertIsNone(row[key])
        self.assertEqual([(t["phase"], t["outcome"], t["exit_code"]) for t in self.index["preparation"]],
                         [("tuning", "not_run", 2)])

    def test_frozen_sources(self):
        # В shallow checkout доступна только текущая копия. Не подменяем ею исторический SHA.
        commit = self.freeze["source_sha"]
        if subprocess.run(["git", "cat-file", "-e", commit + "^{commit}"], cwd=ROOT,
                          stderr=subprocess.DEVNULL).returncode:
            self.skipTest("Углубите историю Git для проверки файлов исходного commit")
        for filename, expected in self.freeze["files_sha256"].items():
            data = subprocess.check_output(["git", "show", f"{commit}:{filename}"], cwd=ROOT)
            self.assertEqual(sha256(data).hexdigest(), expected, filename)

    def test_warehouse(self):
        runs = self.index["attempts"][:6]
        profile = self.freeze["profiles"]["warehouse"]
        scenario = read(ROOT / profile["scenario"])
        for row in runs:
            with self.subTest(slot=row["slot"]):
                name = row["slot"]
                folder = HERE / name
                self.assertEqual(row["files"], {f"{name}/{f}": digest(folder / f)
                                  for f in ("events.jsonl", "report.json", "state.json")})
                report = read(folder / "report.json")
                state = read(folder / "state.json")
                self.schemas["report"].validate(report)
                self.assertEqual(report["scenario_sha256"], profile["sha256"])
                self.assertEqual(report["adapter_version"], profile["adapter_version"])
                self.assertEqual(report["core_version"], self.freeze["core_version"])
                self.assertEqual(row["model_digest"], self.freeze["model"]["digest"])
                self.assertEqual((row["exit_code"], report["outcome"], report["provenance"]), (0, "success", "actual"))
                self.assertEqual(state["run_id"], row["run_id"])
                for key in ("run_id", "environment_id", "controller_kind", "seed", "outcome", "reason",
                            "provenance", "actions_attempted", "actions_succeeded", "model_calls",
                            "duration_seconds", "tokens", "cost"):
                    self.assertEqual(report[key], row[key])
                events = [json.loads(line) for line in (folder / "events.jsonl").read_bytes().splitlines()]
                self.assertEqual((events[0]["type"], events[-1]["type"]), ("run.started", "run.finished"))
                start = events[0]["payload"]
                self.assertEqual(start["budgets"], profile["budgets"])
                self.assertEqual(start["scenario_sha256"], profile["sha256"])
                self.assertEqual(start["seed"], row["seed"])
                if row["controller_kind"] == "llm":
                    self.assertEqual(start["controller"]["model"], self.freeze["model"]["name"])
                    self.assertEqual(row["after"]["digest"], row["model_digest"])
                    self.assertEqual(row["model_calls"], 2)
                    self.assertGreater(row["tokens"], 0)
                else:
                    self.assertEqual(row["model_calls"], 0)
                    self.assertIsNone(row["tokens"])
                self.assertIsNone(row["cost"])
                for k, v in events[-1]["payload"].items():
                    self.assertEqual(v, report[k])
                # Сверяем каждое наблюдение и результат с детерминированным переходом склада.
                adapter = WarehouseAdapter(row["run_id"])
                observed = adapter.reset(scenario, row["seed"])
                seen, checks, commands = set(), {}, []
                last_plan = last_observation = None
                for i, event in enumerate(events, 1):
                    self.schemas["event"].validate(event)
                    self.assertEqual(event["sequence"], i)
                    self.assertEqual(event["run_id"], row["run_id"])
                    self.assertEqual(event["source"], {k: row[k] for k in ("controller_kind", "environment_id")})
                    self.assertEqual(event["provenance"], "actual")
                    self.assertNotIn(event["event_id"], seen)
                    self.assertIn(event["parent_event_id"], seen if i > 1 else {None})
                    seen.add(event["event_id"])
                    payload, kind = event["payload"], event["type"]
                    if kind == "observation.received":
                        self.schemas["observation"].validate(payload["observation"])
                        self.assertEqual(payload["observation"], observed)
                        last_observation = event["event_id"]
                    elif kind.startswith("plan."):
                        self.assertEqual(payload["observation_event_id"], last_observation)
                        self.assertEqual(payload.get("previous_plan_event_id"), last_plan)
                        last_plan = event["event_id"]
                    elif kind == "action.started":
                        self.assertEqual(payload["observation_event_id"], last_observation)
                        self.assertEqual(event["parent_event_id"], last_plan)
                        action = payload["action"]
                        self.schemas["action"].validate(action)
                        self.assertIn(action["name"], profile["allowed_actions"])
                        validate_arguments(action["arguments"], adapter.capabilities()["action_schemas"][action["name"]])
                        self.assertEqual(action["expected_revision"], observed["revision"])
                        expected = adapter.act(event["actor_id"], action)
                        commands.append(action)
                    elif kind in ("action.finished", "action.failed"):
                        self.schemas["action-result"].validate(payload["result"])
                        self.assertEqual(event["parent_event_id"], events[i - 2]["event_id"])
                        self.assertEqual(payload["result"], expected)
                        observed = adapter.observe(scenario["actor_id"])
                    elif kind.startswith("check."):
                        self.assertEqual(event["parent_event_id"], last_observation)
                        self.assertEqual(event["evidence_refs"], ["state.json"])
                        checks[payload["check_id"]] = payload["passed"]
                self.assertEqual([a["name"] for a in commands], ["pickup", "place"])
                self.assertEqual(commands[-1]["arguments"]["cell_id"], "B")
                self.assertEqual(events[5]["payload"]["observation"]["data"]["cells"]["A"], "foreign-cargo-1")
                self.assertEqual(state, adapter.evaluation_snapshot())
                evaluated = WarehouseEvaluator().evaluate(row["run_id"], state, scenario)
                self.assertTrue(evaluated["goal_achieved"] and evaluated["invariants_hold"])
                self.assertEqual(checks, {c["id"]: c["passed"] for c in evaluated["checks"]})
                self.assertEqual(checks, {c["id"]: c["passed"] for c in report["checks"]})
                self.assertEqual(checks, row["checks"])
        self.assertEqual(sum(r["tokens"] for r in runs if r["tokens"] is not None), 16755)

    def test_demo(self):
        browser = read(HERE / "demo/browser.json")
        events = [json.loads(line) for line in (HERE / "warehouse-llm-67/events.jsonl").read_bytes().splitlines()]
        self.assertEqual(browser["run_id"], events[0]["run_id"])
        self.assertEqual(browser["imports"], [r["slot"] for r in self.index["attempts"][:6]])
        for file, record in browser["files"].items():
            self.assertEqual(digest(HERE / "demo" / file), record["sha256"])
            for index, event_id in record["events"].items():
                self.assertEqual(events[int(index)-1]["event_id"], event_id)


if __name__ == "__main__":
    unittest.main()
