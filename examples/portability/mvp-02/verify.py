"""Проверка двух сред, включая неудачные попытки. Не запускает Studio и LLM."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from poligon67.adapters.gsa67 import CourierAdapter, CourierEvaluator
from poligon67.adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from poligon67.validation import validate_arguments

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TUNING = ROOT / "examples/gsa67/bcc9ae2"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Series(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.freeze = read(HERE / "freeze.json")
        cls.index = read(HERE / "manifest.json")
        cls.probes = read(TUNING / "tuning.json")
        cls.schemas = {p.name.split(".")[0]: Draft202012Validator(read(p), format_checker=FormatChecker())
                       for p in (ROOT / "contracts").glob("*.schema.json")}

    def test_freeze(self):
        freeze = self.freeze
        index = self.index
        self.assertEqual(index["freeze_sha256"], digest(HERE / "freeze.json"))
        self.assertEqual(index["tuning_sha256"], digest(TUNING / "tuning.json"))
        self.assertEqual(freeze["studio"]["sha256"], digest(TUNING / "edit.json"))
        self.assertEqual(freeze["series"], index["series"])
        self.assertEqual(freeze["source_sha"], index["runtime_sha"])
        self.assertFalse(freeze["dirty"])
        self.assertFalse(any(freeze["model"]["remote_fields_set"].values()))
        self.assertEqual(freeze["tuning"], [r["attempt"] for r in self.probes["attempts"]])
        self.assertEqual(freeze["tuning"], [f"tune{i:02}" for i in range(1, 7)])
        slots = [f"{env}-{kind}-{seed}" for env in ["warehouse", "gsa67"]
                 for seed in range(67, 70) for kind in ["scripted", "llm"]]
        self.assertEqual([s["slot"] for s in freeze["slots"]], slots)
        self.assertEqual([r["attempt"] for r in index["attempts"]], slots)
        self.assertEqual(len({r["run_id"] for r in index["attempts"] + self.probes["attempts"]}), 18)
        for slot, r in zip(freeze["slots"], index["attempts"]):
            self.assertTrue(slot["eligible"])
            for name in ("seed", "environment_id", "controller_kind"):
                self.assertEqual(r[name], slot[name])
            self.assertEqual(r["phase"], "evaluation")
        for r in self.probes["attempts"]:
            self.assertEqual(r["phase"], "tuning")

    def test_source_history(self):
        source = self.freeze["source_sha"]
        self.assertEqual(source, "371425e832d82abf29ec8f7f518cef68d3e4f70c")
        head = "60af1784634ef00e64dfd0c6343ea101ec27595d"
        if subprocess.run(["git", "cat-file", "-e", head + "^{commit}"], cwd=ROOT, stderr=subprocess.DEVNULL).returncode:
            self.skipTest("Для исторических хешей нужна полная копия Git")
        self.assertEqual({r["source_sha"] for r in self.index["attempts"]}, {head})
        changes = subprocess.check_output(["git", "diff", "--name-only", source, head], cwd=ROOT, text=True)
        self.assertEqual(changes.strip(), "examples/portability/mvp-02/freeze.json")
        for filename, expected in self.freeze["files_sha256"].items():
            data = subprocess.check_output(["git", "show", f"{source}:{filename}"], cwd=ROOT)
            self.assertEqual(sha256(data).hexdigest(), expected, filename)

    def test_artifacts(self):
        for base, rows in [(HERE, self.index["attempts"]), (TUNING, self.probes["attempts"])]:
            for r in rows:
                with self.subTest(attempt=r["attempt"]):
                    self.check_run(base / r["attempt"], r)

    def check_run(self, folder, row):
        env = row["environment_id"]
        city = env == "gsa67"
        profile = self.freeze["profiles"][env]
        source = ROOT / profile["scenario"]
        scenario = read(source)
        self.schemas["scenario"].validate(scenario)
        self.assertEqual(digest(source), profile["sha256"])
        self.assertEqual(row["scenario_sha256"], profile["sha256"])
        self.assertFalse(row["dirty"])
        self.assertEqual(row["model"]["digest"], self.freeze["model"]["digest"])
        self.assertEqual(row["model"]["version"], self.freeze["model"]["version"])
        self.assertEqual(row["config"], self.freeze["config"] | {"P67_CITY_FILE": self.freeze["profiles"]["gsa67"]["file"]})
        self.assertEqual(row["budgets"], scenario["budgets"])
        self.assertEqual(row["budgets"], profile["budgets"])
        self.assertEqual(profile["allowed_actions"], scenario["allowed_actions"])
        self.assertEqual(row["files"], {p.name: digest(p) for p in folder.iterdir() if p.is_file()})
        report = read(folder / "report.json")
        state = read(folder / "state.json") if (folder / "state.json").exists() else None
        self.schemas["report"].validate(report)
        self.assertEqual(report["provenance"], "actual")
        self.assertEqual(report["adapter_version"], profile["adapter_version"])
        self.assertEqual(report["core_version"], self.freeze["core_version"])
        self.assertEqual(row["exit_code"], 0 if row["outcome"] == "success" else
                         2 if row["outcome"] in ("error", "not_run") else 1)
        for k in ("run_id", "environment_id", "controller_kind", "seed", "outcome", "reason",
                  "scenario_sha256", "provenance", "actions_attempted", "actions_succeeded",
                  "duration_seconds", "model_calls", "tokens", "cost"):
            self.assertEqual(row[k], report[k], k)
        self.assertIsNone(report["cost"])
        if report["controller_kind"] == "scripted":
            self.assertEqual(report["model_calls"], 0)
            self.assertIsNone(report["tokens"])
        elif row["after"]["loaded"]:
            self.assertEqual(row["after"]["digest"], row["model"]["digest"])
        events = [json.loads(line) for line in (folder / "events.jsonl").read_bytes().splitlines()]
        self.assertEqual((events[0]["type"], events[-1]["type"]), ("run.started", "run.finished"))
        start = events[0]["payload"]
        self.assertEqual(start["scenario_sha256"], row["scenario_sha256"])
        self.assertEqual(start["budgets"], row["budgets"])
        self.assertEqual(start["seed"], row["seed"])
        if report["controller_kind"] == "llm":
            self.assertEqual(start["controller"]["model"], row["model"]["name"])
        for k, v in events[-1]["payload"].items():
            self.assertEqual(v, report[k])
        adapter = (CourierAdapter if city else WarehouseAdapter)(row["run_id"])
        if not city:
            observed = adapter.reset(scenario, row["seed"])
        seen, checks, commands, successes = set(), {}, [], 0
        observation_id = plan = None
        for seq, event in enumerate(events, 1):
            self.schemas["event"].validate(event)
            self.assertEqual(event["sequence"], seq)
            self.assertEqual(event["run_id"], row["run_id"])
            self.assertEqual(event["source"], {k: row[k] for k in ("controller_kind", "environment_id")})
            self.assertEqual(event["provenance"], "actual")
            self.assertNotIn(event["event_id"], seen)
            self.assertIn(event["parent_event_id"], seen if seq > 1 else {None})
            seen.add(event["event_id"])
            payload, kind = event["payload"], event["type"]
            if kind == "observation.received":
                obs = payload["observation"]
                observation_id = event["event_id"]
                self.schemas["observation"].validate(obs)
                if city:
                    Draft202012Validator(adapter.capabilities()["observation_schema"]).validate(obs["data"])
                else:
                    self.assertEqual(obs, observed)
            elif kind.startswith("plan."):
                self.assertEqual(payload["observation_event_id"], observation_id)
                self.assertEqual(payload.get("previous_plan_event_id"), plan)
                plan = event["event_id"]
            elif kind == "action.started":
                self.assertEqual(payload["observation_event_id"], observation_id)
                self.assertEqual(event["parent_event_id"], plan or observation_id)
                action = payload["action"]
                self.schemas["action"].validate(action)
                self.assertIn(action["name"], profile["allowed_actions"])
                validate_arguments(action["arguments"], adapter.capabilities()["action_schemas"][action["name"]])
                self.assertEqual(action["expected_revision"], obs["revision"])
                commands.append(action)
                if not city:
                    expected = adapter.act(event["actor_id"], action)
            elif kind in ("action.finished", "action.failed"):
                result = payload["result"]
                self.schemas["action-result"].validate(result)
                self.assertEqual(result["action_id"], commands[-1]["action_id"])
                self.assertEqual(event["parent_event_id"], events[seq-2]["event_id"])
                successes += int(result["status"] == "succeeded")
                if not city:
                    self.assertEqual(result, expected)
                    observed = adapter.observe(scenario["actor_id"])
            elif kind.startswith("check."):
                self.assertEqual(event["parent_event_id"], observation_id)
                self.assertEqual(event["evidence_refs"], ["state.json"])
                checks[payload["check_id"]] = payload["passed"]
        self.assertEqual((len(commands), successes), (row["actions_attempted"], row["actions_succeeded"]))
        self.assertEqual(checks, row["checks"])
        self.assertEqual(checks, {c["id"]: c["passed"] for c in report["checks"]})
        if city:
            audit = read(folder / "studio.json")
            self.assertTrue(audit["stopped"])
            self.assertEqual(audit["run_id"], row["run_id"])
            self.assertEqual(row["mcp_preflight_sha256"], self.freeze["studio"]["sha256"])
            if state:
                self.assertEqual(state["initial"], dict(mode="Memory", players=1, schema=6, coins=0,
                                                       deliveries=0, orders=0, pending=0))
                self.assertEqual(state["build_sha256"], self.freeze["studio"]["game_build"])
                snapshots = [op for op in audit["operations"] if "facts" in op]
                self.assertEqual(snapshots[-1], dict(facts=state["events"], profile=state["profile"]))
        else:
            self.assertEqual(state, adapter.evaluation_snapshot())
        if state:
            self.assertEqual(state["run_id"], row["run_id"])
            evaluator = (CourierEvaluator if city else WarehouseEvaluator)()
            evaluator.validate(scenario)
            result = evaluator.evaluate(row["run_id"], state, scenario)
            self.assertEqual(checks, {v["id"]: v["passed"] for v in result["checks"]})
            if row["outcome"] == "success":
                self.assertTrue(result["goal_achieved"] and result["invariants_hold"])
        else:
            self.assertEqual(row["outcome"], "error")


    def test_browser(self):
        media = read(HERE / "demo/browser.json")
        self.assertEqual(media["imports"], [r["attempt"] for r in self.index["attempts"]])
        self.assertEqual(media["replay_requests"], [])
        self.assertEqual(len(media["clips"]), 2)
        for file, value in media["files"].items():
            self.assertEqual(digest(HERE / "demo" / file), value)
        for clip in media["clips"]:
            events = [json.loads(e) for e in (HERE / clip["slot"] / "events.jsonl").read_bytes().splitlines()]
            self.assertEqual(events[0]["run_id"], clip["run_id"])
            for index, event_id in clip["event_refs"].items():
                self.assertEqual(events[int(index)-1]["event_id"], event_id)
            for filename, seq in clip["screens"].items():
                self.assertIn(filename, media["files"])
                self.assertIn(str(seq), clip["event_refs"])


if __name__ == "__main__":
    unittest.main()
