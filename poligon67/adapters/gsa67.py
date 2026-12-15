"""Пеший курьер. Допуск к тестовой сессии отделён от discovery."""

from __future__ import annotations

from copy import deepcopy
import re
import time
from typing import Protocol

from .studio import DROPS, player_input
from ..core.interfaces import RunDeadlineExceeded
from ..validation import ConfigurationError, require_uuid, validate_action, validate_scenario

ACTIONS = {"walk_hub": "Подойти к киоску", "take_order": "Взять заказ у киоска",
           "walk_drop": "Дойти до адреса заказа", "deliver": "Вручить посылку у адресата"}
CHECKS = {"order_received": ("courier_started", {}), "delivered": ("courier_completed", {}),
          "reward_granted": ("courier_reward", {"coins": 100})}


class CourierSession(Protocol):
    """Доверенная граница новой тестовой сессии. Реальный Play пока не допущен."""

    def start(self, run_id: str, timeout: float) -> dict: ...
    def public(self, timeout: float) -> dict: ...
    def send(self, name: str, arguments: dict, timeout: float) -> None: ...
    def facts(self, timeout: float) -> dict: ...


def _validate(scenario):
    validate_scenario(scenario)
    checks = {c["id"]: (c["kind"], c["parameters"]) for c in scenario["evaluation"]["checks"]}
    expected = CHECKS
    if scenario["scenario_id"] == "gsa67-courier-v2" and scenario["scenario_version"] == "2.0.0":
        expected = CHECKS | {"reward_granted": ("courier_reward", {"day": 100, "night": 150})}
    if (scenario["environment_id"] != "gsa67" or scenario["actor_id"] != "agent-1"
            or scenario["setup"] or scenario["goal"]["parameters"] or scenario["perturbations"]
            or scenario["allowed_actions"] != list(ACTIONS) or checks != expected
            or scenario["budgets"] != dict(max_actions=6, max_seconds=300, max_model_calls=8)):
        raise ConfigurationError("Требуется профиль обычного пешего курьера GSA67 v1")


class CourierAdapter:
    def __init__(self, run_id: str, session: CourierSession | None = None):
        require_uuid(run_id, "run_id")
        self.run_id = run_id
        self.session = session
        self.cache = {}
        self.revision = 0
        self.started = self.uncertain = self.ready = False
        self.delivery_confirmed = False
        self.limit = 0
        self.clock = time.monotonic

    def validate(self, scenario):
        _validate(scenario)
        if getattr(self.session, "requires_v2", False) and (
            scenario["scenario_id"], scenario["scenario_version"]) != ("gsa67-courier-v2", "2.0.0"):
            raise ConfigurationError("Для города bcc9ae2 требуется профиль v2")
        if self.session is None:
            raise ConfigurationError("GSA67 NOT RUN. Нет согласованной изолированной сессии и источника RewardGranted")

    def capabilities(self):
        return dict(environment_id="gsa67", adapter_version="0.2.1", supports_reset=self.session is not None,
                    supports_multi_actor=False, action_schemas={
                        name: dict(type="object", description=label, properties={}, required=[], additionalProperties=False)
                        for name, label in ACTIONS.items()},
                    observation_schema=dict(type="object", required=["at_hub", "destination", "at_drop"],
                        additionalProperties=False, properties=dict(at_hub={"type": "boolean"},
                        destination={"enum": [None, *DROPS]}, at_drop={"type": "boolean"})))

    def bind_deadline(self, deadline, clock):
        if self.started:
            raise RuntimeError("Нельзя менять предел запущенной сессии")
        self.limit, self.clock = deadline, clock

    def _call(self, fn, *args, cap=5, dispatch=False):
        now = self.clock()
        end = min(now + cap, self.limit)
        try:
            if end <= now:
                raise TimeoutError("Исчерпан бюджет Studio")
            if dispatch:
                self.uncertain = True
            value = fn(*args, end - now)
            if self.clock() >= end:
                raise TimeoutError("Поздний ответ Studio")
            return value
        except TimeoutError as error:
            # Между отправкой и подтверждением истечение времени не доказывает отказ.
            if not self.uncertain and self.clock() >= self.limit:
                raise RunDeadlineExceeded from error
            raise

    def _read(self):
        data = self._call(self.session.public)
        if (type(data["at_hub"]) is not bool or type(data["at_drop"]) is not bool
                or data["destination"] not in (None, *DROPS)):
            raise ValueError("Неизвестный формат HUD")
        return {key: data[key] for key in ("at_hub", "at_drop", "destination")}

    def reset(self, scenario, seed=None):
        self.validate(scenario)
        if self.started:
            raise RuntimeError("Нужна новая сессия")
        self.started = True
        status = self._call(self.session.start, self.run_id, cap=40)
        if (status.get("memory") is not True or status.get("fresh") is not True
                or status.get("isolated") is not True or type(status.get("players")) is not int
                or status["players"] != 1):
            raise RuntimeError("Изоляция Player не подтверждена")
        self.variable_rate = scenario["scenario_version"] == "2.0.0"
        self.actor = scenario["actor_id"]
        self.data = self._read()
        if self.data["destination"] is not None:
            raise RuntimeError("Заказ уже существует")
        self.ready = True
        return self.observe(self.actor)

    def observe(self, actor_id):
        if not self.ready or self.uncertain or actor_id != self.actor:
            raise RuntimeError("Наблюдение недоступно")
        return dict(schema_version="1.0", actor_id=actor_id, revision=self.revision, data=deepcopy(self.data))

    def evaluation_snapshot(self):
        if not self.ready:
            raise RuntimeError("Снимок недоступен")
        facts = self._call(self.session.facts)
        # Очередь выплаты и публикация Completed асинхронны. Одно окно
        # ожидания на заказ, включая автоматическое вручение при ходьбе.
        if not self.uncertain and not self.delivery_confirmed:
            checks = _checks(self.run_id, facts, variable_rate=self.variable_rate)
            if checks["delivered"]:
                self.delivery_confirmed = True
                for _ in range(8):
                    if checks["reward_granted"] or not checks["delivered"]:
                        break
                    time.sleep(min(0.25, max(0, self.limit - self.clock())))
                    facts = self._call(self.session.facts)
                    checks = _checks(self.run_id, facts, variable_rate=self.variable_rate)
        return deepcopy(facts)

    def act(self, actor_id, action):
        validate_action(action)
        if not self.ready or self.uncertain:
            raise RuntimeError("Неизвестен эффект предыдущего действия")
        key = actor_id, action["idempotency_key"]

        def result(code, status="rejected"):
            response = dict(schema_version="1.0", action_id=action["action_id"], code=code, status=status,
                            admission="rejected" if status == "rejected" else "accepted",
                            message=code, state_revision=self.revision, duplicate=False, evidence_refs=[])
            self.cache.setdefault(key, deepcopy((action, response)))
            return response

        if key in self.cache:
            old, response = self.cache[key]
            if old != action:
                return result("idempotency_conflict")
            return deepcopy(response) | {"duplicate": True}
        name = action["name"]
        if actor_id != self.actor:
            return result("unknown_actor")
        if name not in ACTIONS:
            return result("invalid_action")
        if action["arguments"]:
            return result("invalid_arguments")
        if action["expected_revision"] != self.revision:
            return result("stale_observation")
        if self.delivery_confirmed:
            return result("order_completed")
        current = self._read()
        if current != self.data:
            # Например, стекло вручено самой средой за время генерации решения.
            self.data = current
            self.revision += 1
            return result("stale_observation")
        dest = self.data["destination"]
        if not {"walk_hub": not dest and not self.data["at_hub"],
                "take_order": not dest and self.data["at_hub"], "walk_drop": dest and not self.data["at_drop"],
                "deliver": dest and self.data["at_drop"]}[name]:
            return result("precondition_failed", "failed")

        # После возможной передачи команды любое исключение запрещает следующую мутацию.
        tool, args = player_input(name, dest)
        old_limit = self.limit
        self.limit = min(old_limit, self.clock() + 40)
        try:
            self._call(self.session.send, tool, args, cap=40, dispatch=True)
            for _ in range(8):
                data = self._read()
                if name in ("deliver", "walk_drop") and data["destination"] is None:
                    # Исчезновение задания бывает и при провале.
                    facts = self._call(self.session.facts)
                    completed = _checks(self.run_id, facts)["delivered"]
                else:
                    completed = False
                if {"walk_hub": data["at_hub"] and not data["destination"],
                    "take_order": bool(data["destination"]),
                    "walk_drop": (data["at_drop"] and data["destination"] == dest) or completed,
                    "deliver": completed}[name]:
                    self.data = data
                    self.revision += 1
                    self.uncertain = False
                    return result("ok", "succeeded")
                time.sleep(min(0.25, max(0, self.limit - self.clock())))
            raise TimeoutError("Эффект команды не подтверждён")
        finally:
            self.limit = old_limit


def _checks(run_id, snapshot, *, variable_rate=False):
    player = snapshot.get("player")
    events = snapshot.get("events", [])
    starts = [e for e in events if e["event"] == "CourierStarted"]
    finished = [e for e in events if e["event"] == "CourierCompleted"]
    grants = [e for e in events if e["event"] == "RewardGranted"]
    start, end, grant = (items[0] if len(items) == 1 else {} for items in (starts, finished, grants))
    received = bool(snapshot.get("run_id") == run_id and isinstance(player, str) and player
                    and start.get("player") == player and start.get("personal") is False
                    and isinstance(start.get("order"), str) and start["order"]
                    and start.get("drop") in DROPS and type(start.get("generation")) is int)
    delivered = (received and all(start[k] == end.get(k) for k in ("player", "order", "generation", "drop"))
                 and events.index(start) < events.index(end))
    rate_ok = grant.get("amount") == 100
    if variable_rate:
        issued, _, source = str(grant.get("reward", "")).partition("/")
        night = issued.isdigit() and 210 <= int(issued) % 360 < 330
        profile = snapshot.get("profile", {})
        amount = 150 if night else 100
        rate_ok = (issued.isdigit() and source == grant.get("source") and grant.get("night") is night
                   and grant.get("amount") == amount and profile.get("coins") == amount
                   and profile.get("mode") == "Memory" and profile.get("deliveries") == 1
                   and profile.get("pending") == 0 and profile.get("orders") == 0)
    paid = bool(delivered and isinstance(end.get("reward"), str) and end["reward"]
                and grant.get("reward") == end["reward"] and grant.get("player") == player
                and grant.get("source") == f"courier/{start['order']}/{player}" and rate_ok
                and events.index(end) < events.index(grant))
    return dict(order_received=received, delivered=delivered, reward_granted=paid)


class CourierEvaluator:
    def validate(self, scenario):
        _validate(scenario)

    def evaluate(self, run_id, snapshot, scenario):
        passed = _checks(run_id, snapshot, variable_rate=scenario["scenario_version"] == "2.0.0")
        labels = ["Выдача заказа", "Доставка того же заказа", "Выплата по тарифу заказа"]
        return dict(goal_achieved=all(passed.values()), invariants_hold=snapshot.get("run_id") == run_id,
                    checks=[dict(id=k, passed=v, message=label + (" подтверждена" if v else " не подтверждена"),
                                 evidence_refs=[]) for (k, v), label in zip(passed.items(), labels)])
