"""Складской baseline по правилам; это не языковая модель."""

from __future__ import annotations


class WarehouseController:
    kind = "scripted"
    controller_kind = "scripted"

    def decide(self, goal: dict, observation: dict, capabilities: dict, history: list[dict]) -> dict:
        parameters = goal["parameters"]
        target, primary = parameters["parcel_id"], parameters["primary_cell"]
        data = observation["data"]
        picked_up = data["parcel"]["location"] != "dock"
        plan = [
            {"id": "pickup", "label": "Взять целевой груз", "status": "succeeded" if picked_up else "active"},
            {"id": "place-primary", "label": f"Разместить в {primary}", "status": "planned"},
        ]
        if not picked_up:
            return {"kind": "action", "name": "pickup", "arguments": {"parcel_id": target},
                    "reason": "Груз находится в зоне приёмки, руки свободны", "plan": plan}
        if data["holding"] != target:
            return {"kind": "stop", "reason": "Удерживаемого груза нет; результат должен подтвердить оценщик", "plan": plan}
        destination = primary if data["cells"][primary] is None else None
        if destination is None:
            plan[1]["status"] = "cancelled"
            destination = next((cell for cell in parameters["fallback_cells"] if data["cells"][cell] is None), None)
            if destination is None:
                return {"kind": "stop", "reason": "Нет разрешённого свободного места для груза", "plan": plan}
            plan.append({"id": f"place-fallback-{destination}", "label": f"Разместить в {destination}", "status": "active"})
            reason = f"Основная ячейка {primary} занята; {destination} свободна и разрешена целью"
        else:
            plan[1]["status"] = "active"
            reason = f"Основная ячейка {primary} свободна, груз удерживается участником"
        return {"kind": "action", "name": "place", "arguments": {"parcel_id": target, "cell_id": destination},
                "reason": reason, "plan": plan}


class CourierController:
    """Выбирает шаг только по публичному HUD и разрешениям текущей сессии."""

    kind = "scripted"

    def decide(self, goal: dict, observation: dict, capabilities: dict, history: list[dict]) -> dict:
        data = observation["data"]
        if data["destination"]:
            name = "deliver" if data["at_drop"] else "walk_drop"
        elif any(item["observation"]["data"]["destination"] for item in history):
            return {"kind": "stop", "reason": "Заказ исчез из наблюдения", "plan": []}
        else:
            name = "take_order" if data["at_hub"] else "walk_hub"
        if name not in capabilities["action_schemas"]:
            return {"kind": "stop", "reason": "Требуемое действие недоступно", "plan": []}
        reason = {"walk_hub": "До киоска нужно дойти", "take_order": "У киоска можно взять заказ",
                  "walk_drop": "Виден адрес получателя", "deliver": "Игрок рядом с адресатом"}[name]
        return {"kind": "action", "name": name, "arguments": {}, "reason": reason,
                "plan": [{"id": name, "label": reason, "status": "active"}]}
