"""Локальный StudioMCP на macOS. Команда discovery работает только в Edit."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import select
import subprocess
import time

BINARY = Path("/Applications/RobloxStudio.app/Contents/MacOS/StudioMCP")
PROBE = '''local s = game:GetService("ServerScriptService")
local c = s:FindFirstChild("CityChaos")
local svc = c and c:FindFirstChild("services")
local b = game:GetService("ServerStorage"):FindFirstChild("BuildInfo")
return game:GetService("HttpService"):JSONEncode({version=version(), place=game.PlaceId, universe=game.GameId, revision=game.PlaceVersion, city=svc ~= nil and svc:FindFirstChild("CourierService") ~= nil, lobby=s:FindFirstChild("Terminal") ~= nil, sha=b and b:GetAttribute("GitSHA") or "", cloud=game.PlaceId ~= 0 or game.GameId ~= 0, players=#game:GetService("Players"):GetPlayers()})'''
# WorldLayout, 7f6593f. Снаружи нельзя подставить координаты или путь Instance.
DROPS = {"drop_residential": (-142, -58), "drop_police": (78, -45), "drop_park": (0, -124),
         "drop_pier": (154, 25), "drop_plaza": (56, -20)}


def player_input(action, destination):
    client = {"datamodel_type": "Client"}
    if action in ("walk_hub", "walk_drop"):
        if action == "walk_drop" and destination not in DROPS:
            raise ValueError("Нет публичной точки доставки")
        x, z = (-14, 22) if action == "walk_hub" else DROPS[destination]
        return "character_navigation", dict(client, x=x, y=0.2, z=z, speed_multiplier=1)
    if action in ("take_order", "deliver"):
        return "user_keyboard_input", dict(client, actions=[
            {"action": "keyDown", "key_code": "E"}, {"action": "wait", "wait_time_ms": 350},
            {"action": "keyUp", "key_code": "E"}])
    raise ValueError("Неизвестный ввод")


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class _Stdio:
    """Один запрос за раз. Неполная строка и уведомления не продлевают deadline."""

    def __init__(self, process, deadline):
        self.process, self.deadline = process, deadline
        self.sequence = 0
        self.pending = b""
        os.set_blocking(process.stdout.fileno(), False)
        os.set_blocking(process.stdin.fileno(), False)

    def request(self, method, params, *, notification=False, timeout=5):
        self.sequence += 1
        limit = min(time.monotonic() + timeout, self.deadline)
        packet = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            packet["id"] = self.sequence
        data = json.dumps(packet).encode() + b"\n"
        while data:
            left = limit - time.monotonic()
            if left <= 0 or not select.select([], [self.process.stdin], [], left)[1]:
                raise TimeoutError("StudioMCP write")
            data = data[os.write(self.process.stdin.fileno(), data):]
        if notification:
            return
        while time.monotonic() < limit:
            if b"\n" not in self.pending:
                if not select.select([self.process.stdout], [], [], max(0, limit - time.monotonic()))[0]:
                    break
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk or len(self.pending) + len(chunk) > 2**21:
                    raise OSError("StudioMCP stream")
                self.pending += chunk
                continue
            line, self.pending = self.pending.split(b"\n", 1)
            reply = json.loads(line)
            if reply.get("id") != self.sequence:
                continue
            if reply.get("jsonrpc") != "2.0" or "error" in reply:
                raise OSError("StudioMCP RPC")
            return reply["result"]
        raise TimeoutError("StudioMCP read")

    def read(self, tool, studio_id=None):
        args = {}
        if tool == "execute_luau":
            args.update(datamodel_type="Edit", code=PROBE)
        elif tool not in ("list_roblox_studios", "get_studio_state"):
            raise ValueError("Вне разрешённого набора preflight")
        if studio_id:
            args["studio_id"] = studio_id
        result = self.request("tools/call", {"name": tool, "arguments": args})
        if result.get("isError"):
            raise OSError("StudioMCP tool")
        return result["content"][0]["text"]


def _discover(rpc, report):
    init = rpc.request("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                       clientInfo=dict(name="poligon67", version="0.1.0")))
    rpc.request("notifications/initialized", {}, notification=True)
    report.update(server=init["serverInfo"], protocol=init["protocolVersion"])
    tools = rpc.request("tools/list", {})["tools"]
    report["input_schema_sha256"] = {t["name"]: _digest(t["inputSchema"]) for t in sorted(
        tools, key=lambda tool: tool["name"])}
    studios = json.loads(rpc.read("list_roblox_studios"))["studios"]
    for entry in studios:
        state = rpc.read("get_studio_state", entry["id"])
        target = {"edit": entry.get("mode") == "Edit" and "Current Studio Mode: Edit" in state,
                  "persisted_to_cloud": entry.get("persistedToCloud")}
        report["windows"].append(target)
        if not target["edit"]:
            continue
        data = json.loads(rpc.read("execute_luau", entry["id"]))
        target.update({k: data[k] for k in ("version", "city", "lobby", "players", "revision", "cloud")})
        target["build_sha"] = data["sha"] if re.fullmatch("[a-f0-9]{40}", data["sha"]) else None
        default = 0 if entry.get("persistedToCloud") is False else None
        target["identity_matches"] = (entry.get("placeId", default) == data["place"] and
                                      entry.get("universeId", default) == data["universe"])
    if not any(w.get("city") and w["identity_matches"] and w["persisted_to_cloud"] is False
               and w["cloud"] is False for w in report["windows"]):
        report["blockers"].append("Нет локального Edit с серверным CourierService")
    report["discovery"] = "ok"


def preflight(path: Path) -> bool:
    report = dict(utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                  transport="stdio", discovery="error", windows=[], play="not_run",
                  player=None, profile=None, reset=None, blockers=[
                      "Edit не проверяет Memory, reset и тестового Player",
                      "Edit не проверяет серверную квитанцию о награде"])
    with path.open("x", encoding="utf-8") as output:
        try:
            with subprocess.Popen([str(BINARY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, bufsize=0) as process:
                try:
                    _discover(_Stdio(process, time.monotonic() + 30), report)
                finally:
                    process.kill()
        except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError) as error:
            report["blockers"].append(f"Ошибка StudioMCP ({type(error).__name__})")
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return report["discovery"] == "ok"
