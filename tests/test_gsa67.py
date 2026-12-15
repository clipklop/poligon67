"""Контракт с управляемой сессией. Здесь нет Studio и actual-прогонов."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from poligon67.adapters.gsa67 import CourierAdapter, CourierEvaluator
from poligon67.adapters.studio import player_input
from poligon67.cli import run_scenario
from poligon67.core.runner import Runner
from poligon67.validation import ConfigurationError

PATH = Path(__file__).parents[1] / "scenarios/gsa67-courier.json"
SCENARIO = json.loads(PATH.read_text(encoding="utf-8"))


class Session:
    def __init__(self):
        self.now = self.sent = self.reads = 0
        self.mode = "ok"
        self.data = dict(at_hub=False, destination=None, at_drop=False, private="secret")

    def start(self, run_id, timeout):
        self.run_id = run_id
        return dict(memory=True, players=1, fresh=True, isolated=True)

    def public(self, timeout):
        self.reads += 1
        return self.data

    def send(self, name, arguments, timeout):
        self.sent += 1
        if self.mode == "lost":
            raise TimeoutError
        if self.mode == "late":
            self.now += timeout
        if self.mode != "missing":
            self.data["at_hub"] = True

    def facts(self, timeout):
        return dict(run_id=self.run_id, player="local", events=[])


def request():
    return dict(schema_version="1.0", action_id=str(uuid4()), idempotency_key="key",
                name="walk_hub", arguments={}, expected_revision=0)


class CourierTest(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.run = str(uuid4())
        self.adapter = CourierAdapter(self.run, self.session)
        self.adapter.bind_deadline(10, lambda: self.session.now)
        self.obs = self.adapter.reset(SCENARIO)
        self.a = request()

    def act(self, **kw):
        return self.adapter.act("agent-1", self.a | kw)

    def test_no_session_no_events(self):
        with TemporaryDirectory() as output:
            with self.assertRaises(ConfigurationError):
                run_scenario(PATH, Path(output))
            self.assertFalse(list(Path(output).iterdir()))

    def test_reject_before_effect(self):
        for change, code in [({"name": "execute_luau"}, "invalid_action"),
                             ({"arguments": {"x": 1}}, "invalid_arguments"),
                             ({"expected_revision": 9}, "stale_observation")]:
            self.assertEqual(self.act(idempotency_key=code, **change)["code"], code)
        self.assertEqual(self.adapter.act("wrong", self.a)["code"], "unknown_actor")
        self.session.data["at_hub"] = True
        self.assertEqual(self.act()["code"], "stale_observation")
        self.assertTrue(self.adapter.observe("agent-1")["data"]["at_hub"])
        self.assertEqual(self.adapter.observe("agent-1")["revision"], 1)
        self.assertEqual(self.session.sent, 0)

    def test_duplicate_isolation_and_privacy(self):
        self.assertNotIn("private", self.obs["data"])
        self.assertNotIn("player", str(self.adapter.capabilities()))
        self.obs["data"]["at_hub"] = True
        self.assertFalse(self.adapter.observe("agent-1")["data"]["at_hub"])
        self.assertEqual(self.act()["state_revision"], 1)
        self.assertTrue(self.act()["duplicate"])
        self.assertEqual(self.act(name="take_order")["code"], "idempotency_conflict")
        self.assertEqual(self.session.sent, 1)
        with self.assertRaises(RuntimeError):
            self.adapter.reset(SCENARIO)
        other = CourierAdapter(str(uuid4()), Session())
        other.bind_deadline(10, lambda: 0)
        self.assertEqual(other.reset(SCENARIO)["revision"], 0)
        self.assertFalse(other.act("agent-1", self.a)["duplicate"])

    def test_failed_reset_blocks_input(self):
        session = Session()
        session.start = lambda *args: dict(memory=False, players=1, fresh=True, isolated=True)
        adapter = CourierAdapter(self.run, session)
        adapter.bind_deadline(10, lambda: 0)
        with self.assertRaises(RuntimeError):
            adapter.reset(SCENARIO)
        with self.assertRaises(RuntimeError):
            adapter.act("agent-1", self.a)
        self.assertEqual(session.sent, 0)

    def test_runner_supplies_clock_before_reset(self):
        class Stop:
            kind = "scripted"

            def decide(self, goal, observation, capabilities, history):
                return {"kind": "stop", "reason": "Проверка", "plan": []}

        adapter = CourierAdapter(self.run, Session())
        clock = lambda: 12
        runner = Runner(adapter, Stop(), CourierEvaluator(), run_id=self.run, clock=clock)
        with TemporaryDirectory() as output:
            report = runner.run(SCENARIO, "a" * 64, Path(output))
            self.assertEqual(adapter.limit, 312)
            self.assertIs(adapter.clock, clock)
            self.assertTrue(adapter.ready)
            self.assertNotIn(report["outcome"], ("success", "error"))

    def test_deadline_before_dispatch(self):
        self.session.now = 10
        with self.assertRaises(TimeoutError):
            self.act()
        self.assertEqual(self.session.sent, 0)

    def test_unknown_effect_latches_and_polling_is_bounded(self):
        for mode in ("late", "lost", "missing"):
            with self.subTest(mode=mode):
                self.setUp()
                self.session.mode = mode
                with self.assertRaises(TimeoutError):
                    self.act()
                with self.assertRaises(RuntimeError):
                    self.act(idempotency_key="retry")
                self.assertEqual(self.session.sent, 1)
                self.assertLessEqual(self.session.reads, 10)

    def test_fixed_input(self):
        with self.assertRaises(ValueError):
            player_input("walk_drop", "invalid")
        self.assertEqual(player_input("take_order", None)[1]["actions"][0]["key_code"], "E")
        self.assertEqual(player_input("walk_drop", "drop_park")[1]["z"], -124)

    def test_only_linked_facts_count(self):
        base = dict(player="local", order="a", generation=1, drop="drop_park")
        grant = dict(event="RewardGranted", player="local", source="courier/a/local",
                     reward="r", amount=100)
        facts = dict(run_id=self.run, player="local", events=[
            base | dict(event="CourierStarted", personal=False),
            base | dict(event="CourierCompleted", reward="r"), grant])
        def evaluate(snapshot):
            return CourierEvaluator().evaluate(self.run, snapshot, SCENARIO)["goal_achieved"]
        self.assertTrue(evaluate(facts))
        for index, changes in [(0, {"personal": True}), (1, {"order": "b"}), (1, {"drop": "other"}),
                               (2, {"player": "x"}), (2, {"amount": 99}), (2, {"reward": "other"}),
                               (2, {"source": "job/Post/x"})]:
            changed = deepcopy(facts)
            changed["events"][index].update(changes)
            self.assertFalse(evaluate(changed))
        self.assertFalse(evaluate(facts | {"run_id": "other"}))
        self.assertFalse(evaluate(facts | {"events": facts["events"][:2], "coins": 100}))
        self.assertFalse(evaluate(facts | {"events": facts["events"] + [grant]}))


class DeliverySession(Session):
    """Время идёт только при ожидании или моделируемой задержке."""

    def __init__(self):
        super().__init__()
        self.payment_at = 0.1
        self.auto = False
        self.completed = False
        self.grant_changes = {}

    def send(self, name, arguments, timeout):
        self.sent += 1
        if self.sent == 1:
            self.data["at_hub"] = True
        elif self.sent == 2:
            self.data["destination"] = "drop_park"
        elif self.sent == 3 and not self.auto:
            self.data.update(at_hub=False, at_drop=True)
        else:
            self.completed = True
            self.data.update(at_hub=False, at_drop=False, destination=None)

    def facts(self, timeout):
        snapshot = super().facts(timeout)
        if not self.completed:
            return snapshot
        base = dict(player="local", order="a", generation=1, drop="drop_park")
        reward = "100/courier/a/local"
        events = snapshot["events"]
        events.extend([base | dict(event="CourierStarted", personal=False),
                       base | dict(event="CourierCompleted", reward=reward)])
        paid = self.now >= self.payment_at
        if paid:
            events.append(dict(event="RewardGranted", player="local", source="courier/a/local",
                               reward=reward, amount=100, night=False) | self.grant_changes)
        snapshot["profile"] = dict(mode="Memory", coins=100 if paid else 0,
                                   deliveries=1, orders=0, pending=int(not paid))
        return snapshot


class CourierBoundaryTest(unittest.TestCase):
    def execute(self, session, decision_time=0, stop_time=0):
        from unittest.mock import patch
        from poligon67.controllers.scripted import CourierController

        class Policy(CourierController):
            def decide(self, goal, observation, capabilities, history):
                if not history:
                    session.now += decision_time
                decision = super().decide(goal, observation, capabilities, history)
                if decision["kind"] == "stop":
                    session.now += stop_time
                return decision

        def advance(seconds):
            session.now += seconds

        run = str(uuid4())
        self.adapter = CourierAdapter(run, session)
        runner = Runner(self.adapter, Policy(), CourierEvaluator(), run_id=run, clock=lambda: session.now)
        scenario = json.loads(PATH.with_name("gsa67-courier-v2.json").read_bytes())
        with TemporaryDirectory() as output, patch("poligon67.adapters.gsa67.time.sleep", advance):
            report = runner.run(scenario, "a" * 64, Path(output))
            state = Path(output, "state.json")
            self.state = json.loads(state.read_bytes()) if state.exists() else None
            self.events = [json.loads(line) for line in Path(output, "events.jsonl").read_text().splitlines()]
        return report["outcome"], report["reason"]

    def test_wait_for_payment_after_manual_or_auto_delivery(self):
        for auto in (False, True):
            with self.subTest(auto=auto):
                session = DeliverySession()
                session.auto = auto
                self.assertEqual(self.execute(session), ("success", "goal_reached"))
                self.assertEqual(session.sent, 3 if auto else 4)
                self.assertEqual(self.state["profile"]["pending"], 0)
                self.assertLessEqual(session.now, 0.25)

    def test_refresh_on_stop_after_poll_window(self):
        session = DeliverySession()
        session.payment_at = 2.1
        self.assertEqual(self.execute(session, stop_time=0.2), ("success", "goal_reached"))
        self.assertEqual(session.sent, 4)
        self.assertEqual(self.state["events"][-1]["event"], "RewardGranted")

    def test_missing_or_unlinked_payment_never_retries_delivery(self):
        for changes in (None, {"reward": "other"}, {"player": "other"}, {"source": "courier/b/local"}):
            with self.subTest(changes=changes):
                session = DeliverySession()
                if changes is None:
                    session.payment_at = float("inf")
                else:
                    session.grant_changes = changes
                self.assertEqual(self.execute(session), ("incomplete", "controller_stopped"))
                self.assertLessEqual(session.now, 2)
                self.assertEqual(session.sent, 4)
                rejected = self.adapter.act("agent-1", request() | {"expected_revision": 4})
                self.assertEqual(rejected["code"], "order_completed")
                self.assertEqual(session.sent, 4)

    def test_payment_wait_respects_deadline(self):
        session = DeliverySession()
        session.payment_at = 301
        self.assertEqual(self.execute(session, decision_time=299.9), ("budget_exceeded", "time_budget"))
        self.assertEqual(session.now, 300)
        self.assertEqual(session.sent, 4)
        self.assertIsNone(self.state)

    def test_freshness_timeout_before_dispatch(self):
        for start, expected in [(299, ("budget_exceeded", "time_budget")), (100, ("error", "adapter_error"))]:
            with self.subTest(start=start):
                session = Session()
                def public(timeout):
                    if session.now:
                        session.now += timeout
                        raise TimeoutError
                    return session.data
                session.public = public
                self.assertEqual(self.execute(session, decision_time=start), expected)
                self.assertEqual(session.sent, 0)
                self.assertEqual(session.now, min(start + 5, 300))
                if start == 299:
                    failed = [e["payload"]["result"] for e in self.events if e["type"] == "action.failed"]
                    self.assertEqual([r["code"] for r in failed], ["time_budget"])
                    self.assertIsNone(self.state)

    def test_final_read_exhausts_budget_without_stale_snapshot(self):
        session = Session()
        def facts(timeout):
            if session.sent:
                session.now += timeout
            return Session.facts(session, timeout)
        session.facts = facts
        self.assertEqual(self.execute(session, decision_time=299), ("budget_exceeded", "time_budget"))
        self.assertEqual(session.sent, 1)
        self.assertIsNone(self.state)
        self.assertEqual(self.events[-1]["payload"]["actions_succeeded"], 1)

    def test_unknown_effect_at_deadline_is_adapter_error(self):
        session = Session()
        session.mode = "late"
        self.assertEqual(self.execute(session, decision_time=299), ("error", "adapter_error"))
        self.assertTrue(self.adapter.uncertain)
        self.assertEqual(session.sent, 1)
