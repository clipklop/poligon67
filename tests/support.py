"""Общие данные проверок; ожидаемые исходы задаются в самих тестах."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

from poligon67.adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from poligon67.controllers.scripted import WarehouseController


ROOT = Path(__file__).resolve().parents[1]
SCENARIO_PATH = ROOT / "scenarios" / "warehouse-transfer.json"


def load_scenario() -> dict:
    return json.loads(SCENARIO_PATH.read_text(encoding="utf-8"))


def action(name: str, arguments: dict | None = None, revision: int = 0,
           *, key: str | None = None, action_id: str | None = None) -> dict:
    return {
        "schema_version": "1.0",
        "action_id": action_id or str(uuid4()),
        "idempotency_key": key or str(uuid4()),
        "name": name,
        "arguments": {} if arguments is None else arguments,
        "expected_revision": revision,
    }


class ManualClock:
    """Время меняется только при явно заданном внешнем событии."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class WaitController:
    kind = "scripted"
    controller_kind = "scripted"

    def decide(self, goal, observation, capabilities, history):
        return {
            "kind": "action",
            "name": "wait",
            "arguments": {},
            "reason": "Тестовая политика ожидания не достигает цели.",
            "plan": [{"id": "wait", "label": "Ожидать", "status": "active"}],
        }


class StopController:
    kind = "scripted"
    controller_kind = "scripted"

    def decide(self, goal, observation, capabilities, history):
        return {"kind": "stop", "reason": "Готово", "plan": []}


class RunFixtureMixin:
    def temp_path(self) -> Path:
        directory = tempfile.TemporaryDirectory(prefix="poligon67-test-")
        self.addCleanup(directory.cleanup)
        return Path(directory.name)

    def run_case(self, scenario=None, *, controller=None, adapter_factory=None,
                 evaluator=None, clock=None):
        from poligon67.core.runner import Runner

        if scenario is None:
            scenario = load_scenario()
        run_id = str(uuid4())
        adapter = (adapter_factory or WarehouseAdapter)(run_id)
        evaluator = evaluator if evaluator is not None else WarehouseEvaluator()
        policy = controller if controller is not None else WarehouseController()
        output = self.temp_path() / "run"
        kwargs = {"run_id": run_id}
        if clock is not None:
            kwargs["clock"] = clock
        runner = Runner(adapter, policy, evaluator, **kwargs)
        source = json.dumps(scenario, ensure_ascii=False).encode("utf-8")
        report = runner.run(scenario, hashlib.sha256(source).hexdigest(), output, seed=67)
        events = [json.loads(line) for line in
                  (output / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        return report, events, adapter, output

    def cli(self, *args: str):
        return subprocess.run(
            [sys.executable, "-m", "poligon67", *args],
            cwd=ROOT, capture_output=True, text=True, timeout=15, check=False,
        )
