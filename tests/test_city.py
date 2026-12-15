"""Проверки разбора фактов bcc9ae2 без Studio."""

import json
from pathlib import Path
import unittest

from poligon67.adapters.city import decode_log, walk_code
from poligon67.adapters.gsa67 import CourierEvaluator

SCENARIO = json.loads((Path(__file__).parents[1] / "scenarios/gsa67-courier-v2.json").read_bytes())


class FactsTest(unittest.TestCase):
    def evaluate(self, issued, amount, item, *, replace=None):
        log = f"""ignored
p67 CourierStarted true abc 1 drop_park false -
p67 CourierCompleted true abc 1 drop_park false {issued}/courier/abc
p67 RewardGranted true abc {issued}/courier/abc {amount} {item}"""
        if replace:
            log = log.replace(*replace)
        snapshot = dict(player="local", run_id="run", events=decode_log(log, "p67"),
                        profile=dict(mode="Memory", coins=amount, deliveries=1, orders=0, pending=0))
        return CourierEvaluator().evaluate("run", snapshot, SCENARIO)["goal_achieved"]

    def test_route_is_closed(self):
        for value in (0, 5, float("nan")):
            with self.assertRaises(ValueError):
                walk_code("drop_park", value)
        with self.assertRaises(KeyError):
            walk_code("arbitrary", 3)
        code = walk_code("drop_park", 4)
        self.assertIn("Vector3.new(0,0.2,-124)", code)
        self.assertIn("humanoid:Move(direction,false)", code)
        self.assertIn("UnbindFromRenderStep(binding)", code)

    def test_rate_boundaries_and_linkage(self):
        for t in (209, 330, 360):
            self.assertTrue(self.evaluate(t, 100, "-"))
        for t in (210, 329, 570):
            self.assertTrue(self.evaluate(t, 150, "Night"))
        self.assertFalse(self.evaluate(210, 100, "-"))
        self.assertFalse(self.evaluate(330, 150, "Night"))
        self.assertFalse(self.evaluate(329, 150, "-"))
        for change in (("Granted true", "Granted false"), ("abc 210/", "xyz 210/"),
                       ("Started true", "Started false"), ("false -", "true -"),
                       ("false 210/", "false 211/"), ("p67 Reward", "old Reward")):
            self.assertFalse(self.evaluate(210, 150, "Night", replace=change))
