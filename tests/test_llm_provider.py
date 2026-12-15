"""HTTP boundary tests use fake connections; no server or model is contacted."""

from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch

from poligon67.providers.openai_compatible import (
    _DeadlineReader, HTTPResult, MAX_REQUEST_BYTES, MAX_RESPONSE_BYTES, OpenAICompatibleProvider,
    ProviderConfig, ProviderFailure, StdlibTransport,
)
from poligon67.validation import ConfigurationError
from tests.support import ManualClock


class FakeSocket:
    def __init__(self):
        self.timeouts = []

    def settimeout(self, value):
        self.timeouts.append(value)


class FakeResponse:
    def __init__(self, body=b"{}", *, status=200, declared=None, clock=None, delay=0):
        self.body, self.status, self.declared = body, status, declared
        self.clock, self.delay, self.reads = clock, delay, 0

    def close(self):
        pass

    def getheader(self, name):
        return self.declared if name == "Content-Length" else None

    def read1(self, size):
        self.reads += 1
        if self.clock:
            self.clock.advance(self.delay)
        value, self.body = self.body[:size], self.body[size:]
        return value


class FakeConnection:
    def __init__(self, response):
        self.response = response
        self.sock, self.closed, self.requests = FakeSocket(), False, []

    def connect(self):
        pass

    def request(self, method, path, body, headers):
        self.requests.append((method, path, body, headers))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


class ProviderBoundaryTests(unittest.TestCase):
    def config(self, **kwargs):
        return ProviderConfig(base_url="https://provider.invalid/v1", model="chosen-model",
                              api_key="unit-test-secret", **kwargs)

    def test_loopback_keeps_default_token_limit_field(self):
        config = ProviderConfig.from_env({
            "P67_LLM_BASE_URL": "http://127.0.0.1:11434/v1", "P67_LLM_MODEL": "chosen-model",
        })
        body = json.loads(OpenAICompatibleProvider(config).encode_request([], {}))
        self.assertEqual(body["max_completion_tokens"], 2048)
        self.assertNotIn("max_tokens", body)

    def test_ollama_profile_sends_only_max_tokens_with_configured_limit(self):
        config = ProviderConfig.from_env({
            "P67_LLM_BASE_URL": "http://127.0.0.1:11434/v1", "P67_LLM_MODEL": "chosen-model",
            "P67_LLM_TOKEN_LIMIT_FIELD": "max_tokens", "P67_LLM_MAX_COMPLETION_TOKENS": "768",
        })
        body = json.loads(OpenAICompatibleProvider(config).encode_request([], {}))
        self.assertEqual(body["max_tokens"], 768)
        self.assertNotIn("max_completion_tokens", body)

    def test_explicit_config_enforces_tls_and_secret_free_error_messages(self):
        rejected = [
            {"base_url": "http://provider.invalid/v1"},
            {"base_url": "https://user:unit-test-secret@provider.invalid/v1"},
            {"base_url": "https://provider.invalid/v1?key=unit-test-secret"},
            {"base_url": "https://provider.invalid/v1#unit-test-secret"},
            {"base_url": "https://provider.invalid:99999/v1"},
            {"api_key": ""},
            {"model": ""},
            {"max_attempts": 0},
            {"max_attempts": 4},
            {"timeout_seconds": float("inf")},
            {"response_format": "automatic_fallback"},
        ]
        for change in rejected:
            with self.subTest(change=change):
                values = {"base_url": "https://provider.invalid/v1",
                          "model": "chosen-model", "api_key": "unit-test-secret", **change}
                with self.assertRaises(ConfigurationError) as caught:
                    ProviderConfig(**values)
                self.assertNotIn("unit-test-secret", str(caught.exception))
        for base in ["http://localhost:8000/v1", "http://127.0.0.1:8000/v1", "http://[::1]:8000/v1"]:
            self.assertEqual(ProviderConfig(base, "chosen-model").endpoint_path, "/v1/chat/completions")
        with self.assertRaises(ConfigurationError):
            ProviderConfig.from_env({"OPENAI_API_KEY": "unit-test-secret"})
        with self.assertRaises(ConfigurationError) as caught:
            ProviderConfig.from_env({"P67_LLM_BASE_URL": "https://provider.invalid/v1",
                                     "P67_LLM_MODEL": "chosen-model",
                                     "P67_LLM_MAX_ATTEMPTS": "unit-test-secret"})
        self.assertNotIn("unit-test-secret", str(caught.exception))

    def test_https_request_uses_exact_path_auth_and_finite_socket_timeouts(self):
        response = FakeResponse(b'{"ok":true}', declared="11")
        connection = FakeConnection(response)
        with patch("poligon67.providers.openai_compatible.http.client.HTTPSConnection",
                   return_value=connection) as factory:
            result = StdlibTransport().post(self.config(), b"{}", 2)
        self.assertEqual(result.body, b'{"ok":true}')
        self.assertEqual(connection.requests[0][:3], ("POST", "/v1/chat/completions", b"{}"))
        self.assertEqual(connection.requests[0][3]["Authorization"], "Bearer unit-test-secret")
        self.assertEqual(factory.call_args.args[0], "provider.invalid")
        self.assertTrue(all(0 < value <= 2 for value in connection.sock.timeouts))
        self.assertTrue(connection.closed)

    def test_redirect_is_never_followed_or_read(self):
        response = FakeResponse(b"redirect-secret", status=302)
        connection = FakeConnection(response)
        with patch("poligon67.providers.openai_compatible.http.client.HTTPSConnection",
                   return_value=connection) as factory:
            result = StdlibTransport().post(self.config(), b"{}", 2)
        self.assertEqual(result, HTTPResult(302, b""))
        self.assertEqual(factory.call_count, 1)
        self.assertEqual(response.reads, 0)
        self.assertTrue(connection.closed)

    def test_response_limit_covers_declared_and_streamed_sizes(self):
        for response in [
            FakeResponse(b"", declared=str(MAX_RESPONSE_BYTES + 1)),
            FakeResponse(b"x" * (MAX_RESPONSE_BYTES + 1)),
        ]:
            with self.subTest(declared=response.declared):
                connection = FakeConnection(response)
                with patch("poligon67.providers.openai_compatible.http.client.HTTPSConnection",
                           return_value=connection):
                    with self.assertRaisesRegex(ProviderFailure, "response_too_large"):
                        StdlibTransport().post(self.config(), b"{}", 2)
                self.assertTrue(connection.closed)

    def test_request_limit_prevents_connection(self):
        with patch("poligon67.providers.openai_compatible.http.client.HTTPSConnection") as factory:
            with self.assertRaisesRegex(ProviderFailure, "request_too_large"):
                StdlibTransport().post(self.config(), b"x" * (MAX_REQUEST_BYTES + 1), 2)
            factory.assert_not_called()

    def test_deadline_is_checked_between_response_chunks(self):
        clock = ManualClock()
        response = FakeResponse(b"x" * 32768, clock=clock, delay=1)
        connection = FakeConnection(response)
        with patch("poligon67.providers.openai_compatible.http.client.HTTPSConnection",
                   return_value=connection):
            with self.assertRaisesRegex(ProviderFailure, "request_timeout"):
                StdlibTransport(clock=clock).post(self.config(), b"{}", 2)
        self.assertEqual(response.reads, 2)
        self.assertEqual(connection.sock.timeouts[-2:], [2, 1])
        self.assertTrue(connection.closed)

    def test_json_mode_is_explicit_and_never_automatically_downgraded(self):
        schema = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
        for mode in ["json_schema", "json_object"]:
            provider = OpenAICompatibleProvider(self.config(response_format=mode))
            body = json.loads(provider.encode_request([{"role": "user", "content": "JSON"}], schema))
            self.assertEqual(body["model"], "chosen-model")
            self.assertEqual(body["response_format"]["type"], mode)
            self.assertEqual("json_schema" in body["response_format"], mode == "json_schema")
        provider = OpenAICompatibleProvider(self.config())
        with self.assertRaisesRegex(ProviderFailure, "request_too_large"):
            provider.encode_request([{"role": "user", "content": "x" * MAX_REQUEST_BYTES}], schema)
        with self.assertRaisesRegex(ProviderFailure, "secret_in_request"):
            provider.encode_request([{"role": "user", "content": "unit-test-secret"}], schema)

    def test_envelope_parser_rejects_duplicate_keys_and_large_response(self):
        class Transport:
            def __init__(self, body):
                self.body = body
            def post(self, *_):
                return HTTPResult(200, self.body)
        for body, code in [
            (b'{"choices":[],"choices":[]}', "invalid_json"),
            (b"x" * (MAX_RESPONSE_BYTES + 1), "response_too_large"),
        ]:
            provider = OpenAICompatibleProvider(self.config(), Transport(body))
            with self.assertRaisesRegex(ProviderFailure, code):
                provider.complete(b"{}", 1)

    def test_deadline_also_applies_inside_header_buffer_reads(self):
        clock = ManualClock()
        socket = FakeSocket()

        class SlowRaw(io.BytesIO):
            def readinto(self, buffer):
                clock.advance(2)
                return super().readinto(buffer)

        def remaining():
            if clock.now >= 1:
                raise ProviderFailure("request_timeout", retryable=True)
            return 1 - clock.now

        reader = _DeadlineReader(SlowRaw(b"HTTP/1.1 200 OK"), socket, remaining)
        with self.assertRaisesRegex(ProviderFailure, "request_timeout"):
            reader.readinto(bytearray(32))
        self.assertEqual(socket.timeouts, [1])
        reader.close()

    def test_usage_is_only_a_valid_provider_reported_integer(self):
        class Transport:
            def __init__(self, tokens):
                self.tokens = tokens
            def post(self, *_):
                return HTTPResult(200, json.dumps({
                    "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                    "usage": {"total_tokens": self.tokens},
                }).encode())
        for reported, expected in [(None, None), (True, None), (-1, None),
                                   (1.5, None), (12, 12), (0, 0)]:
            with self.subTest(reported=reported):
                provider = OpenAICompatibleProvider(self.config(), Transport(reported))
                self.assertEqual(provider.complete(b"{}", 1).total_tokens, expected)


if __name__ == "__main__":
    unittest.main()
