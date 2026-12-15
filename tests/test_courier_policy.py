"""Проверка решений без Studio и сети."""

import unittest
from uuid import uuid4

from poligon67.adapters.gsa67 import CourierAdapter
from poligon67.cli import CONTROLLERS
from poligon67.validation import validate_decision


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.policy = CONTROLLERS["gsa67", "scripted"]()
        self.caps = CourierAdapter(str(uuid4())).capabilities()

    def decide(self, hub=False, dest=None, drop=False, history=()):
        data = dict(at_hub=hub, destination=dest, at_drop=drop, reward="private")
        choice = self.policy.decide({}, {"data": data}, self.caps, list(history))
        validate_decision(choice)
        self.assertNotIn("private", str(choice))
        return choice

    def test_allowed_path(self):
        for action, args in [("walk_hub", ()), ("take_order", (True,)),
                             ("walk_drop", (True, "drop_park")), ("deliver", (False, "drop_park", True))]:
            decision = self.decide(*args)
            self.assertIn(action, self.caps["action_schemas"])
            self.assertEqual((decision["name"], decision["arguments"]), (action, {}))

    def test_no_fallback_or_second_order(self):
        self.caps["action_schemas"].pop("walk_hub")
        self.assertEqual(self.decide()["kind"], "stop")
        self.assertEqual(self.decide(True, history=[{"observation": {"data": {"destination": "drop_park"}}}])["kind"], "stop")
