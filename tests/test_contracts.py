"""Дополнительная проверка внешних схем; jsonschema не нужен runtime."""

import json
import unittest

try:
    from jsonschema import Draft202012Validator, FormatChecker
except ImportError:
    Draft202012Validator = None
    FormatChecker = None

from tests.support import ROOT, RunFixtureMixin, load_scenario


@unittest.skipIf(Draft202012Validator is None,
                 "Дополнительная проверка схем: jsonschema не установлен")
class JsonSchemaCompatibilityTests(RunFixtureMixin, unittest.TestCase):
    def test_real_run_and_nested_payloads_match_published_schemas(self):
        schemas = {}
        for path in (ROOT / "contracts").glob("*.schema.json"):
            schema = json.loads(path.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            schemas[path.name.removesuffix(".schema.json")] = Draft202012Validator(
                schema, format_checker=FormatChecker())
        scenario = load_scenario()
        schemas["scenario"].validate(scenario)
        report, events, _, _ = self.run_case(scenario)
        schemas["report"].validate(report)
        for event in events:
            schemas["event"].validate(event)
            if event["type"] == "observation.received":
                schemas["observation"].validate(event["payload"]["observation"])
            if event["type"] == "action.started":
                schemas["action"].validate(event["payload"]["action"])
            if event["type"] in {"action.finished", "action.failed"}:
                schemas["action-result"].validate(event["payload"]["result"])


if __name__ == "__main__":
    unittest.main()
