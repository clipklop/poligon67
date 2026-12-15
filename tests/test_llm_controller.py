"""M1 unit tests with mocked transport; none are real LLM runs."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from poligon67.adapters.warehouse import WarehouseAdapter
from poligon67.cli import run_scenario
from poligon67.controllers.llm import LLMController
from poligon67.providers.openai_compatible import (
    HTTPResult, OpenAICompatibleProvider, ProviderConfig,
)
from poligon67.validation import ConfigurationError
from tests.support import ROOT, SCENARIO_PATH, ManualClock, RunFixtureMixin, load_scenario


def decision(name="wait", arguments=None, *, label="Действовать"):
    return {"kind": "action", "name": name, "arguments": arguments or {},
            "reason": "Выбор по текущему наблюдению.",
            "plan": [{"id": "task", "label": label, "status": "active"}]}


def completion(value=None, *, content=None, tokens=7, refusal=None, finish="stop"):
    if content is None and value is not None:
        content = json.dumps({"decision": value}, ensure_ascii=False)
    return HTTPResult(200, json.dumps({
        "choices": [{"message": {"content": content, "refusal": refusal},
                     "finish_reason": finish}],
        "usage": {"total_tokens": tokens} if tokens is not None else None,
    }, ensure_ascii=False).encode("utf-8"))


class MockTransport:
    def __init__(self, replies, clock=None, delay=0):
        self.replies, self.requests = list(replies), []
        self.clock, self.delay = clock, delay

    def post(self, config, body, timeout):
        self.requests.append({"body": json.loads(body), "timeout": timeout})
        if self.clock:
            self.clock.advance(self.delay)
        if not self.replies:
            raise AssertionError("Unexpected extra provider attempt")
        value = self.replies.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


def controller(replies, *, max_attempts=2, transport=None, api_key="test-key-never-log"):
    transport = transport if transport is not None else MockTransport(replies)
    config = ProviderConfig("https://provider.invalid/v1", "explicit-test-model",
                            api_key=api_key, max_attempts=max_attempts)
    return LLMController(OpenAICompatibleProvider(config, transport)), transport


def scenario(*, calls=8, actions=6, seconds=10):
    value = load_scenario()
    value["budgets"] = {"max_model_calls": calls, "max_actions": actions,
                        "max_seconds": seconds}
    return value


class LLMControllerTests(RunFixtureMixin, unittest.TestCase):
    def test_mock_provider_drives_runner_and_independent_evaluator_with_v1_schemas(self):
        policy, transport = controller([
            completion(decision("pickup", {"parcel_id": "parcel-1"}, label="Перенести в A")),
            completion(decision("place", {"parcel_id": "parcel-1", "cell_id": "B"},
                                label="После наблюдения перенести в B")),
        ])
        report, events, adapter, _ = self.run_case(scenario(calls=2), controller=policy)
        self.assertEqual((report["outcome"], report["model_calls"], report["tokens"]),
                         ("success", 2, 14))
        self.assertIsNone(report["cost"])
        self.assertEqual(report["controller_kind"], "llm")
        self.assertEqual(adapter.observe("agent-1")["data"]["cells"],
                         {"A": "foreign-cargo-1", "B": "parcel-1"})
        self.assertIn("plan.revised", [event["type"] for event in events])
        self.assertTrue(all(event["source"]["controller_kind"] == "llm" for event in events))
        self.assertEqual(events[0]["payload"]["controller"]["model"], "explicit-test-model")
        for request in transport.requests:
            public = json.loads(request["body"]["messages"][1]["content"])
            self.assertEqual(set(public), {"goal", "observation", "capabilities", "history",
                                          "history_window", "decision_schema"})
            self.assertNotIn("setup", public)
            self.assertNotIn("evaluation", public)
            self.assertNotIn("perturbations", public)
            self.assertNotIn("occupy-primary-after-pickup", json.dumps(public))
            self.assertNotIn("foreign_cargo_unchanged", json.dumps(public))
        self.assertEqual(len(json.loads(transport.requests[0]["body"]["messages"][1]["content"])["history"]), 0)
        self.assertEqual(len(json.loads(transport.requests[1]["body"]["messages"][1]["content"])["history"]), 1)
        import jsonschema
        jsonschema.validate(report, json.loads((ROOT / "contracts/report.schema.json").read_text()))
        event_schema = json.loads((ROOT / "contracts/event.schema.json").read_text())
        for event in events:
            jsonschema.validate(event, event_schema)

    def test_invalid_decisions_never_dispatch_actions(self):
        extra = decision("pickup", {"parcel_id": "parcel-1", "force": True})
        long_reason = decision()
        long_reason["reason"] = "x" * 513
        repeated_plan = decision()
        repeated_plan["plan"] *= 2
        cases = [
            completion(decision("teleport")),
            completion(extra),
            completion(decision("pickup", {"parcel_id": 1})),
            completion(content='{"decision":{"kind":"stop","reason":"a","reason":"b","plan":[]}}'),
            completion(content='{"decision":{"kind":"action","name":"wait","arguments":{"x":NaN},"reason":"a","plan":[]}}'),
            completion(content=chr(96) * 3 + 'json\n{"decision":{}}\n' + chr(96) * 3),
            completion(long_reason),
            completion(repeated_plan),
        ]
        for reply in cases:
            with self.subTest(reply=reply.body[:80]):
                policy, transport = controller([reply], max_attempts=1)
                report, events, adapter, _ = self.run_case(scenario(), controller=policy)
                self.assertEqual((report["outcome"], report["reason"]), ("error", "controller_error"))
                self.assertEqual(report["model_calls"], 1)
                self.assertEqual(report["actions_attempted"], 0)
                self.assertFalse(any(event["type"] == "action.started" for event in events))
                self.assertEqual(adapter.observe("agent-1")["revision"], 0)
                self.assertEqual(len(transport.requests), 1)

    def test_refusal_and_incomplete_completion_are_terminal_with_reported_usage(self):
        for reply, code in [
            (completion(refusal="Provider refused"), "provider_refusal"),
            (completion(decision(), finish="length"), "incomplete_completion"),
        ]:
            with self.subTest(code=code):
                policy, transport = controller([reply])
                report, _, _, _ = self.run_case(scenario(), controller=policy)
                self.assertEqual((report["outcome"], report["reason"]), ("error", "controller_error"))
                self.assertEqual(report["actions_attempted"], 0)
                self.assertEqual((report["model_calls"], report["tokens"]), (1, 7))
                self.assertIn(code, " ".join(report["limitations"]))
                self.assertEqual(len(transport.requests), 1)

    def test_retry_cannot_exceed_model_budget(self):
        policy, transport = controller([completion(content="{broken"), completion(decision())])
        report, events, _, _ = self.run_case(scenario(calls=1), controller=policy)
        self.assertEqual((report["outcome"], report["reason"]), ("budget_exceeded", "model_budget"))
        self.assertEqual((report["model_calls"], report["tokens"], report["actions_attempted"]),
                         (1, 7, 0))
        self.assertEqual(len(transport.requests), 1)
        self.assertFalse(any(event["type"] == "action.started" for event in events))

    def test_transient_retry_counts_and_last_allowed_call_can_succeed(self):
        policy, transport = controller([
            HTTPResult(503, b"private server error"),
            completion(decision("pickup", {"parcel_id": "parcel-1"})),
            completion(decision("place", {"parcel_id": "parcel-1", "cell_id": "B"})),
        ])
        report, _, _, _ = self.run_case(scenario(calls=3), controller=policy)
        self.assertEqual((report["outcome"], report["model_calls"]), ("success", 3))
        self.assertIsNone(report["tokens"], "503 usage is unknown, not invented as zero")
        self.assertIsNone(report["cost"])
        self.assertEqual(len(transport.requests), 3)

    def test_permanent_http_error_does_not_retry_or_leak_body(self):
        key = "test-key-never-log"
        policy, transport = controller([HTTPResult(401, key.encode())], api_key=key)
        report, _, _, output = self.run_case(scenario(), controller=policy)
        self.assertEqual(report["outcome"], "error")
        self.assertEqual(report["model_calls"], 1)
        self.assertIsNone(report["tokens"])
        self.assertIn("http_error_401", " ".join(report["limitations"]))
        self.assertEqual(len(transport.requests), 1)
        for file in output.iterdir():
            self.assertNotIn(key, file.read_text())
        self.assertNotIn(key, repr(policy.provider.config))

    def test_network_exception_and_provider_echo_cannot_leak_key(self):
        key = "test-key-never-log"
        for replies in [
            [OSError(key), OSError(key)],
            [completion({"kind": "stop", "reason": key, "plan": []})],
            [completion(content='{"decision":{"kind":"stop","reason":"\\u0074est-key-never-log","plan":[]}}')],
        ]:
            with self.subTest(replies=len(replies)):
                policy, _ = controller(replies, api_key=key)
                report, _, _, output = self.run_case(scenario(), controller=policy)
                self.assertEqual(report["outcome"], "error")
                self.assertEqual(report["actions_attempted"], 0)
                for file in output.iterdir():
                    self.assertNotIn(key, file.read_text())

    def test_key_in_public_input_is_rejected_before_provider_request(self):
        key = "test-key-never-log"
        policy, transport = controller([], api_key=key)
        value = scenario()
        value["goal"]["description"] = "Example containing " + key
        report, _, _, output = self.run_case(value, controller=policy)
        self.assertEqual((report["outcome"], report["model_calls"]), ("error", 0))
        self.assertIn("secret_in_request", " ".join(report["limitations"]))
        self.assertEqual(transport.requests, [])
        for file in output.iterdir():
            self.assertNotIn(key, file.read_text())

    def test_zero_model_budget_forbids_transport(self):
        policy, transport = controller([])
        report, _, _, _ = self.run_case(scenario(calls=0), controller=policy)
        self.assertEqual((report["outcome"], report["reason"]), ("budget_exceeded", "model_budget"))
        self.assertEqual(report["model_calls"], 0)
        self.assertIsNone(report["tokens"])
        self.assertEqual(transport.requests, [])

    def test_late_response_is_counted_but_never_dispatched(self):
        clock = ManualClock()
        transport = MockTransport([completion(decision())], clock=clock, delay=11)
        policy, _ = controller([], transport=transport)
        report, events, adapter, _ = self.run_case(scenario(seconds=10), controller=policy, clock=clock)
        self.assertEqual((report["outcome"], report["reason"]), ("budget_exceeded", "time_budget"))
        self.assertEqual((report["model_calls"], report["tokens"]), (1, 7))
        self.assertEqual(transport.requests[0]["timeout"], 10)
        self.assertFalse(any(event["type"] == "action.started" for event in events))
        self.assertEqual(adapter.observe("agent-1")["revision"], 0)

    def test_deadline_on_failed_attempt_prevents_retry(self):
        clock = ManualClock()
        transport = MockTransport([HTTPResult(503, b"")], clock=clock, delay=10)
        policy, _ = controller([], transport=transport)
        report, _, _, _ = self.run_case(scenario(seconds=10), controller=policy, clock=clock)
        self.assertEqual((report["outcome"], report["reason"]), ("budget_exceeded", "time_budget"))
        self.assertEqual(report["model_calls"], 1)
        self.assertEqual(len(transport.requests), 1)

    def test_action_budget_bounds_loop_and_history_window_is_finite(self):
        policy, transport = controller([completion(decision()) for _ in range(8)])
        report, _, _, _ = self.run_case(scenario(calls=10, actions=8), controller=policy)
        self.assertEqual((report["outcome"], report["reason"]), ("budget_exceeded", "action_budget"))
        self.assertEqual((report["model_calls"], report["actions_attempted"]), (8, 8))
        lengths = [len(json.loads(item["body"]["messages"][1]["content"])["history"])
                   for item in transport.requests]
        self.assertEqual(lengths, [0, 1, 2, 3, 4, 5, 6, 6])

    def test_model_stop_is_not_confirmed_success(self):
        policy, _ = controller([completion({"kind": "stop", "reason": "Готово", "plan": []})])
        report, _, adapter, _ = self.run_case(scenario(), controller=policy)
        self.assertEqual((report["outcome"], report["reason"]), ("incomplete", "controller_stopped"))
        self.assertEqual(report["actions_attempted"], 0)
        self.assertEqual(adapter.observe("agent-1")["revision"], 0)

    def test_invalid_token_limit_field_prevents_run_and_dispatch(self):
        scenario = ROOT / "scenarios" / "warehouse-transfer-llm.json"
        for field in ("", "model", "auto", "MAX_TOKENS"):
            output = self.temp_path() / "run"
            env = {"P67_LLM_BASE_URL": "http://127.0.0.1:11434/v1",
                   "P67_LLM_MODEL": "chosen-model", "P67_LLM_TOKEN_LIMIT_FIELD": field}
            with self.subTest(field=field), patch.dict(os.environ, env, clear=True), \
                    patch.object(OpenAICompatibleProvider, "complete") as complete:
                with self.assertRaisesRegex(ConfigurationError, "P67_LLM_TOKEN_LIMIT_FIELD"):
                    run_scenario(scenario, output, controller_kind="llm")
                complete.assert_not_called()
                self.assertFalse(output.exists())

    def test_missing_configuration_fails_before_actual_events(self):
        output = self.temp_path() / "not-started"
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ConfigurationError, "P67_LLM_BASE_URL"):
                run_scenario(SCENARIO_PATH, output, controller_kind="llm")
        self.assertFalse(output.exists())

    def test_unknown_action_schema_is_rejected_during_preflight(self):
        class UnsupportedAdapter(WarehouseAdapter):
            def capabilities(self):
                value = super().capabilities()
                value["action_schemas"]["pickup"]["properties"]["parcel_id"]["pattern"] = ".*"
                return value
        policy, transport = controller([])
        with self.assertRaisesRegex(ConfigurationError, "keywords"):
            self.run_case(scenario(), controller=policy, adapter_factory=UnsupportedAdapter)
        self.assertEqual(transport.requests, [])


if __name__ == "__main__":
    unittest.main()
