"""Ограниченный transport Chat Completions, без SDK и скрытых повторов."""

from __future__ import annotations

from dataclasses import dataclass, field
import http.client
import ipaddress
import io
import json
import math
import os
import re
import ssl
import time
from typing import Callable, Mapping, Protocol
from urllib.parse import urlsplit

from ..core.model_budget import ControllerFailure
from ..validation import ConfigurationError

MAX_REQUEST_BYTES = 131072
MAX_RESPONSE_BYTES = 262144


class ProviderFailure(ControllerFailure):
    def __init__(self, code: str, *, retryable: bool = False):
        super().__init__()
        allowed = {
            "invalid_json", "request_too_large", "invalid_response", "response_too_large",
            "request_timeout", "network_error", "invalid_request", "transport_error",
            "secret_in_response", "secret_in_request", "invalid_decision",
            "provider_refusal", "incomplete_completion", "empty_completion",
        }
        self.safe_code = code if (code in allowed or re.fullmatch(r"http_error_[1-5][0-9]{2}", code)) else "provider_error"
        self.args = (self.safe_code,)
        self.retryable = retryable


def strict_json(raw: str | bytes):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def constant(_):
        raise ValueError("nonfinite number")

    def number(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("nonfinite number")
        return value

    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    except (ValueError, UnicodeError, RecursionError):
        raise ProviderFailure("invalid_json", retryable=True) from None


@dataclass(frozen=True)
class ProviderConfig:
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    timeout_seconds: float = 20.0
    max_attempts: int = 2
    max_completion_tokens: int = 2048
    response_format: str = "json_schema"
    token_limit_field: str = "max_completion_tokens"

    def __post_init__(self):
        try:
            url = urlsplit(self.base_url)
            port = url.port
            host = url.hostname
        except (ValueError, AttributeError):
            raise ConfigurationError("P67_LLM_BASE_URL: неверный URL") from None
        if not host or url.username is not None or url.password is not None or url.query or url.fragment:
            raise ConfigurationError("P67_LLM_BASE_URL: нужен URL без userinfo, query и fragment")
        if any(ord(char) < 33 or ord(char) > 126 for char in self.base_url):
            raise ConfigurationError("P67_LLM_BASE_URL: недопустимые символы URL")
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host.lower() == "localhost"
        if url.scheme != "https" and not (url.scheme == "http" and loopback):
            raise ConfigurationError("P67_LLM_BASE_URL: HTTPS обязателен, кроме явно заданного loopback")
        if port is not None and not 1 <= port <= 65535:
            raise ConfigurationError("P67_LLM_BASE_URL: неверный port")
        if not isinstance(self.model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", self.model):
            raise ConfigurationError("P67_LLM_MODEL: явно задайте допустимый идентификатор модели")
        if not isinstance(self.api_key, str) or any(ord(char) < 33 or ord(char) > 126 for char in self.api_key):
            raise ConfigurationError("P67_LLM_API_KEY: неверный формат")
        if len(self.api_key) > 4096 or (not loopback and not self.api_key):
            raise ConfigurationError("P67_LLM_API_KEY: ключ обязателен для удалённого endpoint")
        if type(self.timeout_seconds) not in (int, float) or not math.isfinite(self.timeout_seconds) or not 0 < self.timeout_seconds <= 60:
            raise ConfigurationError("P67_LLM_TIMEOUT_SECONDS: допустимо 0 < timeout <= 60")
        if type(self.max_attempts) is not int or not 1 <= self.max_attempts <= 3:
            raise ConfigurationError("P67_LLM_MAX_ATTEMPTS: допустимо 1..3, включая первую попытку")
        if type(self.max_completion_tokens) is not int or not 64 <= self.max_completion_tokens <= 8192:
            raise ConfigurationError("P67_LLM_MAX_COMPLETION_TOKENS: допустимо 64..8192")
        if self.token_limit_field not in ("max_completion_tokens", "max_tokens"):
            raise ConfigurationError("P67_LLM_TOKEN_LIMIT_FIELD: max_completion_tokens или max_tokens")
        if self.response_format not in ("json_schema", "json_object"):
            raise ConfigurationError("P67_LLM_RESPONSE_FORMAT: json_schema или json_object")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None):
        values = os.environ if env is None else env
        if not values.get("P67_LLM_BASE_URL") or not values.get("P67_LLM_MODEL"):
            raise ConfigurationError(
                "LLM не настроен: задайте P67_LLM_BASE_URL и P67_LLM_MODEL; подмена baseline не выполняется"
            )
        try:
            return cls(
                base_url=values["P67_LLM_BASE_URL"], model=values["P67_LLM_MODEL"],
                api_key=values.get("P67_LLM_API_KEY", ""),
                timeout_seconds=float(values.get("P67_LLM_TIMEOUT_SECONDS", "20")),
                max_attempts=int(values.get("P67_LLM_MAX_ATTEMPTS", "2")),
                max_completion_tokens=int(values.get("P67_LLM_MAX_COMPLETION_TOKENS", "2048")),
                token_limit_field=values.get("P67_LLM_TOKEN_LIMIT_FIELD", "max_completion_tokens"),
                response_format=values.get("P67_LLM_RESPONSE_FORMAT", "json_schema"),
            )
        except (ValueError, TypeError) as error:
            if isinstance(error, ConfigurationError):
                raise
            raise ConfigurationError("Числовая настройка P67_LLM имеет неверный формат") from None

    @property
    def endpoint_path(self) -> str:
        return urlsplit(self.base_url).path.rstrip("/") + "/chat/completions"


@dataclass(frozen=True)
class HTTPResult:
    status: int
    body: bytes


class Transport(Protocol):
    def post(self, config: ProviderConfig, body: bytes, timeout: float) -> HTTPResult: ...


class _DeadlineReader(io.RawIOBase):
    """Keep the deadline active inside http.client header/body reads as well."""

    def __init__(self, raw, socket, remaining):
        self.raw, self.socket, self.remaining = raw, socket, remaining
        self.received = 0

    def readable(self):
        return True

    def readinto(self, buffer):
        self.socket.settimeout(self.remaining())
        count = self.raw.readinto(buffer)
        self.received += count or 0
        # Includes status and headers; body has its own smaller explicit cap.
        if self.received > MAX_RESPONSE_BYTES + 65536:
            raise ProviderFailure("response_too_large")
        self.remaining()
        return count

    def close(self):
        try:
            self.raw.close()
        finally:
            super().close()


class _DeadlineSocket:
    def __init__(self, socket, remaining):
        self.socket, self.remaining = socket, remaining

    def __getattr__(self, name):
        return getattr(self.socket, name)

    def makefile(self, mode):
        # SocketIO retains its descriptor when http.client closes a connection
        # before consuming a Connection: close response.
        raw = self.socket.makefile(mode, buffering=0)
        return io.BufferedReader(_DeadlineReader(raw, self.socket, self.remaining))


class StdlibTransport:
    """Никаких redirects; timeout уменьшается между операциями и чтениями."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic):
        self.clock = clock

    def post(self, config: ProviderConfig, body: bytes, timeout: float) -> HTTPResult:
        if len(body) > MAX_REQUEST_BYTES:
            raise ProviderFailure("request_too_large")
        url = urlsplit(config.base_url)
        deadline = self.clock() + timeout

        def remaining():
            value = deadline - self.clock()
            if value <= 0:
                raise ProviderFailure("request_timeout", retryable=True)
            return value

        connection = None
        response = None
        try:
            if url.scheme == "https":
                connection = http.client.HTTPSConnection(
                    url.hostname, url.port, timeout=remaining(), context=ssl.create_default_context())
            else:
                connection = http.client.HTTPConnection(url.hostname, url.port, timeout=remaining())
            connection.connect()
            # HTTPResponse может закрыть connection.sock при Connection: close.
            # Сохраняем ссылку на socket до чтения заголовков.
            socket = connection.sock
            if socket is not None:
                connection.sock = _DeadlineSocket(socket, remaining)

            def refresh_timeout():
                value = remaining()
                if socket is not None:
                    socket.settimeout(value)

            headers = {"Content-Type": "application/json", "Accept": "application/json"}
            if config.api_key:
                headers["Authorization"] = "Bearer " + config.api_key
            refresh_timeout()
            connection.request("POST", config.endpoint_path, body=body, headers=headers)
            refresh_timeout()
            response = connection.getresponse()
            if not 200 <= response.status < 300:
                # Тело ошибки не требуется и не попадает в trace/log.
                return HTTPResult(response.status, b"")
            content_length = response.getheader("Content-Length")
            if content_length is not None:
                try:
                    declared = int(content_length)
                except ValueError:
                    raise ProviderFailure("invalid_response") from None
                if declared < 0 or declared > MAX_RESPONSE_BYTES:
                    raise ProviderFailure("response_too_large")
            chunks, length = [], 0
            while True:
                refresh_timeout()
                chunk = response.read1(min(8192, MAX_RESPONSE_BYTES + 1 - length))
                if not chunk:
                    break
                chunks.append(chunk)
                length += len(chunk)
                if length > MAX_RESPONSE_BYTES:
                    raise ProviderFailure("response_too_large")
            remaining()
            return HTTPResult(response.status, b"".join(chunks))
        except ProviderFailure:
            raise
        except (OSError, http.client.HTTPException):
            raise ProviderFailure("network_error", retryable=True) from None
        finally:
            if response is not None:
                response.close()
            if connection is not None:
                connection.close()


@dataclass(frozen=True)
class Completion:
    content: str | None
    refusal: bool
    finish_reason: str | None
    total_tokens: int | None


class OpenAICompatibleProvider:
    def __init__(self, config: ProviderConfig, transport: Transport | None = None):
        self.config = config
        self.transport = transport if transport is not None else StdlibTransport()

    def contains_secret(self, value) -> bool:
        """Check decoded JSON strings, including keys; escaping cannot hide a key."""
        if not self.config.api_key:
            return False
        pending = [value]
        while pending:
            current = pending.pop()
            if isinstance(current, str) and self.config.api_key in current:
                return True
            if isinstance(current, dict):
                pending.extend(current.keys())
                pending.extend(current.values())
            elif isinstance(current, list):
                pending.extend(current)
        return False

    def describe(self) -> dict:
        model = self.config.model
        if self.config.api_key:
            model = model.replace(self.config.api_key, "[redacted]")
        return {"provider": "openai_compatible", "model": model,
                "response_format": self.config.response_format}

    def encode_request(self, messages: list[dict], decision_schema: dict) -> bytes:
        response_format = {"type": self.config.response_format}
        if self.config.response_format == "json_schema":
            response_format["json_schema"] = {
                "name": "poligon67_decision", "strict": True, "schema": decision_schema,
            }
        request = {"model": self.config.model, "messages": messages,
                   self.config.token_limit_field: self.config.max_completion_tokens,
                   "response_format": response_format, "stream": False}
        try:
            body = json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError, RecursionError, UnicodeError):
            raise ProviderFailure("invalid_request") from None
        if len(body) > MAX_REQUEST_BYTES:
            raise ProviderFailure("request_too_large")
        if self.config.api_key and self.config.api_key.encode("utf-8") in body:
            raise ProviderFailure("secret_in_request")
        return body

    def complete(self, body: bytes, timeout: float) -> Completion:
        try:
            result = self.transport.post(self.config, body, timeout)
        except ProviderFailure:
            raise
        except Exception:
            # Пользовательский transport тоже не может протащить exception text/ключ.
            raise ProviderFailure("transport_error", retryable=True) from None
        if type(result.status) is not int or not isinstance(result.body, bytes):
            raise ProviderFailure("invalid_response", retryable=True)
        if not 200 <= result.status < 300:
            retryable = result.status in (408, 429) or 500 <= result.status <= 599
            raise ProviderFailure("http_error_" + str(result.status), retryable=retryable)
        if len(result.body) > MAX_RESPONSE_BYTES:
            raise ProviderFailure("response_too_large")
        value = strict_json(result.body)
        if not isinstance(value, dict):
            raise ProviderFailure("invalid_response", retryable=True)
        usage = value.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        if type(tokens) is not int or not 0 <= tokens <= 2**53 - 1:
            tokens = None
        choices = value.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ProviderFailure("invalid_response", retryable=True)
        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ProviderFailure("invalid_response", retryable=True)
        content = message.get("content")
        if content is not None and not isinstance(content, str):
            raise ProviderFailure("invalid_response", retryable=True)
        return Completion(content=content, refusal=bool(message.get("refusal")),
                          finish_reason=choice.get("finish_reason"), total_tokens=tokens)
