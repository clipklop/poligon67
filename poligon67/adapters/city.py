"""Узкий транспорт Studio. Только отдельная локальная копия CityChaos bcc9ae2."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import time

from .studio import BINARY, DROPS, _Stdio, player_input
from ..validation import ConfigurationError

BUILD = "32eb5823ae650e9ecb5f7e69d0ed733f8a212a9f38ca7cb0b53671b389437814"
FILENAME = "P67-City-bcc9ae2.rbxlx"
# Дополнительная сверка открытых модулей с Git, чтобы обнаружить локальную правку в Edit.
MODULES = {"ProfileConfig": 19516972, "EventBus": 3541382467, "DayNightCycle": 1547870939,
           "WorldLayout": 4197400792, "ActivityRules": 2965637440, "EconomyService": 2540027493,
           "Bootstrap": 3482821505, "CourierService": 2948937361}
EDIT = '''local srv=game:GetService("ServerScriptService").CityChaos
local ss=game:GetService("ServerStorage")
local sh=game:GetService("ReplicatedStorage").CityChaos
assert(game:GetService("RunService"):IsStudio() and game.PlaceId==0 and game.GameId==0 and not ss:FindFirstChild("StudioArrival") and ss.BuildInfo:GetAttribute("TestCoins")==nil and #game.Players:GetPlayers()==0)
local values={}
for _,script in {srv.Bootstrap,srv.services.CourierService,srv.progression.EconomyService,srv.progression.ProfileConfig,sh.ActivityRules,sh.WorldLayout,sh.DayNightCycle,srv.services.EventBus} do
 local v=0
 local data=script.Source
 for i=1,#data do v=(v*31+string.byte(data,i))%4294967296 end
 values[script.Name]=v
end
return game:GetService("HttpService"):JSONEncode(values)'''
GUARD = '''assert(game.PlaceId==0 and game.GameId==0 and game:GetService("RunService"):IsStudio())
local players=game:GetService("Players"):GetPlayers()
local h=game:GetService("HttpService")
'''
PROFILE = GUARD + '''
local ss=game:GetService("ServerStorage")
local pd=ss:FindFirstChild("ProfileDiagnostics")
local ad=ss:FindFirstChild("ActivityDiagnostics")
if #players~=1 or not pd or not ad then return "{}" end
local m=pd:Invoke()
local a=ad:Invoke()
local u=a.players[1]
assert(u and u.userId==players[1].UserId)
return h:JSONEncode({players=#players,mode=m.mode,pending=m.pending,coins=u.coins,
 deliveries=u.stats and u.stats.deliveries,schema=u.schema,orders=#a.couriers})
'''
PUBLIC = GUARD + '''
local p=game.Players.LocalPlayer
assert(#players==1 and p==players[1])
local root=p.Character and p.Character:FindFirstChild("HumanoidRootPart")
local loc=workspace:FindFirstChild("ActivityLocations",true)
local prompt=loc and loc:FindFirstChild("CourierStartPrompt",true)
if not root or root.Anchored or not prompt then return "{}" end
local dest=nil
local near=false
local cargo=p:GetAttribute("QuestProp")
if p:GetAttribute("ActiveActivity")=="Courier" then
 local card=p.PlayerGui:FindFirstChild("ActivityDetails",true)
 local goal=card and card:FindFirstChild("Goal")
 local labels={["Пункт: Жилой район · двор"]="drop_residential",["Пункт: Полицейский участок"]="drop_police",
 ["Пункт: Пальмовый парк · вход"]="drop_park",["Пункт: Набережная · пирс"]="drop_pier",
 ["Пункт: Центральная площадь · кафе"]="drop_plaza"}
 dest=goal and labels[goal.Text]
 if not dest then return "{}" end
 local pad=loc:FindFirstChild("Drop_"..dest)
 near=pad~=nil and (root.Position-pad.Position).Magnitude<=13
end
return h:JSONEncode({at_hub=prompt.Enabled and (root.Position-prompt.Parent.Position).Magnitude<=10,
 destination=dest,at_drop=near,glass=cargo=="Glass"})
'''
# На время Play отладчик пишет только связанные серверные факты, без id пользователя.
# prefix — hex из внутреннего UUID запуска. Значения из решений и HUD в Luau не подставляются.
POINTS = GUARD + r"""
local d=game:GetService("ScriptDebuggerService")
local s=game:GetService("ServerScriptService").CityChaos.services
local same="payload.userId == game:GetService('Players'):GetPlayers()[1].UserId"
local reward="string.match(payload.rewardId or '', '^(%d+/courier/[^/]+)/'..tostring(payload.userId)..'$') or '-'"
local source="string.match(payload.source or '', '^courier/([^/]+)/'..tostring(payload.userId)..'$') or '-'"
local order=d:AddBreakpoint(s.CourierService,{Line=117,ContinueExecution=true,
 Condition="eventName == 'CourierStarted' or eventName == 'CourierCompleted' or eventName == 'CourierFailed'",
 LogMessage="'PREFIX',eventName,"..same..",order.runGuid,order.generation,order.dropId,order.personal,"..reward})
local grant=d:AddBreakpoint(s.EventBus,{Line=23,ContinueExecution=true,
 Condition="name == 'RewardGranted' and string.sub(payload.source or '',1,8)=='courier/'",
 LogMessage="'PREFIX',name,"..same..","..source..","..reward..",payload.amount,payload.itemId or '-'"})
return h:JSONEncode({order=order.Verified and order.Line==117,grant=grant.Verified and grant.Line==23})
"""


# Обычное управление Player по путевым точкам. Не меняет мир, скорость и сетевое владение.
WALK = GUARD + """
local p=game.Players.LocalPlayer
assert(#players==1 and p==players[1])
local character=p.Character
local root=character.HumanoidRootPart
local humanoid=character.Humanoid
local target=Vector3.new(TARGET_X,0.2,TARGET_Z)
local start=os.clock()
local service=game:GetService("RunService")
local binding="P67Walk"..h:GenerateGUID(false)
local direction=Vector3.zero
local bound=false
local path=game:GetService("PathfindingService"):CreatePath({
 AgentRadius=2,AgentHeight=5,AgentCanJump=true,WaypointSpacing=4})
local function distance()
 return (target-root.Position).Magnitude
end
local before=distance()
local jumps=0
local jumpedAt=-1
local function finish(status)
 if bound then service:UnbindFromRenderStep(binding) bound=false end
 humanoid:Move(Vector3.zero,false)
 return h:JSONEncode({status=status,jumps=jumps,before=math.floor(before*10),after=math.floor(distance()*10)})
end
path:ComputeAsync(root.Position,target)
if path.Status~=Enum.PathStatus.Success then return finish("no_path") end
local points=path:GetWaypoints()
local i=2
bound=true
service:BindToRenderStep(binding,Enum.RenderPriority.Input.Value+1,function()
 if os.clock()-start>=SEGMENT or p.Character~=character then
  service:UnbindFromRenderStep(binding)
  bound=false
  return
 end
 humanoid:Move(direction,false)
end)
local last=root.Position
local tickAt=os.clock()
while os.clock()-start<SEGMENT do
 if p.Character~=character or humanoid.Health<=0 or humanoid.Sit or root.Anchored then return finish("inactive") end
 if distance()<RADIUS then return finish("near") end
 if i>#points then return finish("end") end
 local dir=(points[i].Position-root.Position)*Vector3.new(1,0,1)
 if dir.Magnitude<1.6 then i+=1
 else
  if (root.Position-last).Magnitude>1.5 then last=root.Position tickAt=os.clock() end
  if os.clock()-tickAt>2 then return finish("blocked") end
  if (os.clock()-tickAt>0.5 or points[i].Action==Enum.PathWaypointAction.Jump)
      and os.clock()-jumpedAt>1 and humanoid:GetStateEnabled(Enum.HumanoidStateType.Jumping)
      and humanoid.FloorMaterial~=Enum.Material.Air then
   humanoid.Jump=true
   jumpedAt=os.clock()
   jumps+=1
  end
  direction=dir.Unit
  if os.clock()-tickAt>1.3 then
   direction=Vector3.new(-direction.Z,0,direction.X)
   local untilTime=math.min(start+SEGMENT,os.clock()+0.45)
   repeat task.wait() until os.clock()>=untilTime
   return finish("blocked")
  end
  task.wait()
 end
end
return finish("segment")
"""


def walk_code(destination, seconds):
    x, z = DROPS[destination] if destination else (-14, 22)
    if not 0 < seconds <= 4:
        raise ValueError("Недопустимая длительность участка")
    return (WALK.replace("TARGET_X", str(x)).replace("TARGET_Z", str(z))
            .replace("SEGMENT", str(seconds)).replace("RADIUS", "7" if destination else "3.5"))


def decode_log(log, prefix):
    events = []
    for line in log.splitlines():
        if not line.startswith(prefix + " "):
            continue
        _, name, same, order, *fields = line.split()
        if same != "true" or not re.fullmatch(r"[a-fA-F0-9-]+", order):
            continue
        event = dict(event=name, player="local", order=order)
        if name == "RewardGranted":
            reward, amount, item = fields
            event.update(source=f"courier/{order}/local", amount=int(amount), night=item == "Night")
        else:
            generation, drop, personal, reward = fields
            event.update(generation=int(generation), drop=drop, personal=personal != "false")
        if reward != "-":
            if not re.fullmatch(r"[0-9]+/courier/[a-fA-F0-9-]+", reward):
                raise ValueError("Формат квитанции")
            event["reward"] = reward + "/local"
        events.append(event)
    return events


class LocalCity:
    requires_v2 = True

    def __init__(self, path: Path):
        if path.name != FILENAME or not path.is_file() or sha256(path.read_bytes()).hexdigest() != BUILD:
            raise ConfigurationError("Требуется проверенная отдельная копия города bcc9ae2")
        self.audit = []
        self.process = None
        self.play = False
        self.glass = False
        self.last = None

    def _tool(self, name, timeout=5, **args):
        entry = dict(tool=name, model=args.get("datamodel_type"), status="unconfirmed")
        self.audit.append(entry)
        result = self.rpc.request("tools/call", {"name": name, "arguments": dict(args, studio_id=self.sid)},
                                  timeout=timeout)
        text = "\n".join(part["text"] for part in result["content"] if part["type"] == "text")
        if result.get("isError"):
            entry["status"] = "error"
            raise OSError("StudioMCP " + name)
        entry["status"] = "returned"
        return text

    def _inspect(self, model, code):
        return json.loads(self._tool("execute_luau", datamodel_type=model, code=code))

    def start(self, run_id, timeout):
        from uuid import UUID
        self.run_id = run_id
        self.prefix = "P67" + UUID(run_id).hex
        end = time.monotonic() + timeout
        self.process = subprocess.Popen([str(BINARY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, bufsize=0)
        self.rpc = _Stdio(self.process, end)
        init = self.rpc.request("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                clientInfo=dict(name="poligon67", version="0.1.0")))
        if init["serverInfo"] != {"name": "RobloxStudio", "version": "1.0.0"}:
            raise ConfigurationError("Версия StudioMCP изменилась")
        self.rpc.request("notifications/initialized", {}, notification=True)
        studios = json.loads(self.rpc.read("list_roblox_studios"))["studios"]
        matches = [s for s in studios if s.get("file") == FILENAME]
        if len(matches) != 1 or matches[0].get("persistedToCloud") is not False or matches[0]["mode"] != "Edit":
            raise ConfigurationError("Нужна единственная локальная копия в Edit")
        self.sid = matches[0]["id"]
        if self._inspect("Edit", EDIT) != MODULES:
            raise ConfigurationError("Открытые модули отличаются от bcc9ae2")
        self.play = True
        self._tool("start_stop_play", timeout=25, is_start=True)
        for _ in range(24):
            if "Server" in self._tool("get_studio_state"):
                profile = self._inspect("Server", PROFILE)
                if profile.get("schema") == 6 and self._inspect("Client", PUBLIC):
                    break
            time.sleep(min(0.35, max(0, end - time.monotonic())))
        else:
            raise TimeoutError("Не готов HUD или Memory")
        if profile != dict(mode="Memory", players=1, coins=0, deliveries=0, orders=0, schema=6, pending=0):
            raise ConfigurationError("Нужен новый пустой профиль Memory")
        self.initial = profile
        self.audit.append(dict(reset=profile))
        if self._inspect("Server", POINTS.replace("PREFIX", self.prefix)) != dict(order=True, grant=True):
            raise ConfigurationError("Недоступны точки наблюдения")
        return dict(memory=True, players=1, isolated=True, fresh=True)

    def public(self, timeout):
        self.rpc.deadline = time.monotonic() + timeout
        for _ in range(8):
            data = self._inspect("Client", PUBLIC)
            if data:
                self.glass = data["glass"]
                self.last = dict(at_hub=data["at_hub"], destination=data.get("destination"), at_drop=data["at_drop"])
                self.audit.append(dict(hud=self.last))
                return self.last.copy()
            time.sleep(min(0.1, max(0, self.rpc.deadline - time.monotonic())))
        raise TimeoutError("Клиентское наблюдение не готово")

    def send(self, name, arguments, timeout):
        if not self.play or self.last is None:
            raise RuntimeError("Нет готового Player")
        end = time.monotonic() + timeout
        dest = self.last["destination"]
        action = ("deliver" if self.last["at_drop"] else "walk_drop") if dest else (
            "take_order" if self.last["at_hub"] else "walk_hub")
        if (name, arguments) != player_input(action, dest):
            raise ConfigurationError("Запрещённый ввод")
        self.rpc.deadline = end
        if name == "character_navigation":
            stalls = 0
            for _ in range(9):
                remaining = end - time.monotonic()
                if remaining < 1:
                    raise TimeoutError("Не осталось времени на участок пути")
                code = walk_code(dest, min(4, remaining - 0.75))
                result = json.loads(self._tool("execute_luau", timeout=6, datamodel_type="Client", code=code))
                self.audit.append(dict(walk=result))
                if result["status"] in ("near", "end", "no_path", "inactive"):
                    break
                stalls = stalls + 1 if result["status"] == "blocked" else 0
                if stalls == 2:
                    break
            return
        if action == "deliver" and self.glass:
            time.sleep(min(2.2, timeout))
            return
        self._tool(name, timeout=timeout, **arguments)

    def facts(self, timeout):
        self.rpc.deadline = time.monotonic() + timeout
        profile = self._inspect("Server", PROFILE)
        if profile.get("mode") != "Memory" or profile.get("players") != 1:
            raise RuntimeError("Потеря изоляции")
        events = decode_log(self._tool("get_console_output"), self.prefix)
        self.audit.append(dict(facts=events, profile=profile))
        return dict(run_id=self.run_id, player="local", build_sha256=BUILD, initial=self.initial,
                    profile=profile, events=events)

    def close(self):
        if not self.process:
            return
        try:
            if self.play:
                self.rpc.deadline = time.monotonic() + 15
                if "Current Studio Mode: Play" in self._tool("get_studio_state"):
                    self._tool("start_stop_play", timeout=12, is_start=False)
                if "Current Studio Mode: Edit" not in self._tool("get_studio_state"):
                    raise RuntimeError("Проверьте остановку Play")
                self.play = False
        finally:
            self.process.kill()
            self.process.wait(timeout=2)
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None
