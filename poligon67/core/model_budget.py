"""Общий бюджет внешних model calls; не зависит от HTTP и игровой среды."""

from __future__ import annotations

from typing import Callable, TypeVar

T = TypeVar("T")


class ModelBudgetExceeded(Exception):
    """Следующий внешний запрос превысил бы max_model_calls."""


class ModelDeadlineExceeded(Exception):
    """Общий deadline запрещает новый запрос или использование позднего ответа."""


class ControllerFailure(Exception):
    """Безопасный код причины; в сообщении нет ответа сервера или секретов."""

    def __init__(self, code: str = "controller_failure"):
        allowed = {"controller_not_prepared", "invalid_public_input", "attempts_exhausted"}
        self.safe_code = code if code in allowed else "controller_failure"
        super().__init__(self.safe_code)


class ModelCallBudget:
    def __init__(self, max_calls: int, deadline: float, clock: Callable[[], float]):
        self.max_calls, self.deadline, self.clock = max_calls, deadline, clock
        self._usage: list[int | None] = []

    @property
    def calls(self) -> int:
        return len(self._usage)

    @property
    def tokens(self) -> int | None:
        if not self._usage or any(value is None for value in self._usage):
            return None
        return sum(self._usage)

    def remaining_seconds(self) -> float:
        remaining = self.deadline - self.clock()
        if remaining <= 0:
            raise ModelDeadlineExceeded
        return remaining

    def invoke(self, operation: Callable[[float], T], *, timeout: float) -> T:
        remaining = self.remaining_seconds()
        if self.calls >= self.max_calls:
            raise ModelBudgetExceeded
        # Слот создаётся до внешнего вызова. Ошибка/отказ/повтор — отдельная попытка.
        self._usage.append(None)
        return operation(min(timeout, remaining))

    def record_usage(self, total_tokens: int | None) -> None:
        if not self._usage:
            raise RuntimeError("Нет начатого model call")
        if type(total_tokens) is int and 0 <= total_tokens <= 2**53 - 1:
            self._usage[-1] = total_tokens

    def check_deadline(self) -> None:
        self.remaining_seconds()
