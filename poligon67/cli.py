"""Точка сборки: только здесь выбираются конкретные реализации среды."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from . import __version__
from .adapters.city import LocalCity
from .adapters.gsa67 import CourierAdapter, CourierEvaluator
from .adapters.studio import preflight
from .adapters.warehouse import WarehouseAdapter, WarehouseEvaluator
from .controllers.scripted import CourierController, WarehouseController
from .controllers.llm import LLMController
from .core.events import ArtifactError
from .core.runner import Runner
from .validation import ConfigurationError, validate_scenario


ENVIRONMENTS = {"warehouse": (WarehouseAdapter, WarehouseEvaluator), "gsa67": (CourierAdapter, CourierEvaluator)}
CONTROLLERS = {("warehouse", "scripted"): WarehouseController, ("gsa67", "scripted"): CourierController}


def _object_without_duplicate_keys(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigurationError(f"JSON содержит повторяющееся поле: {key}")
        result[key] = value
    return result


def run_scenario(path: Path, output_dir: Path, *, controller_kind: str = "scripted",
                 seed: int | None = None) -> dict:
    try:
        raw = Path(path).read_bytes()
        scenario = json.loads(raw.decode("utf-8"), object_pairs_hook=_object_without_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ConfigurationError("Не удалось прочитать сценарий как UTF-8 JSON") from error
    validate_scenario(scenario)
    environment_id = scenario["environment_id"]
    if environment_id not in ENVIRONMENTS:
        raise ConfigurationError(f"Среда {environment_id!r} не подключена")
    factory = (LLMController.from_env if controller_kind == "llm"
               else CONTROLLERS.get((environment_id, controller_kind)))
    if factory is None:
        raise ConfigurationError(f"Контроллер {controller_kind!r} не подключён для этой среды; подмена baseline не выполняется")
    adapter_factory, evaluator_factory = ENVIRONMENTS[environment_id]
    run_id = str(uuid4())
    session = None
    if environment_id == "gsa67" and os.getenv("P67_CITY_FILE"):
        session = LocalCity(Path(os.environ["P67_CITY_FILE"]))
    adapter = adapter_factory(run_id, session) if session else adapter_factory(run_id)
    try:
        runner = Runner(adapter, factory(), evaluator_factory(), run_id=run_id)
        return runner.run(scenario, hashlib.sha256(raw).hexdigest(), Path(output_dir), seed)
    finally:
        if session:
            try:
                session.close()
            finally:
                if session.audit and Path(output_dir).is_dir():
                    with (Path(output_dir) / "studio.json").open("x", encoding="utf-8") as stream:
                        json.dump(dict(run_id=run_id, stopped=not session.play, operations=session.audit),
                                  stream, ensure_ascii=False, indent=2)
                        stream.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Полигон 67 — проверяемое выполнение интерактивного сценария")
    parser.add_argument("--version", action="version", version=f"Полигон 67 {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    studio = commands.add_parser("studio-preflight", help="Проверить StudioMCP в Edit без запуска игры")
    studio.add_argument("--output", type=Path, required=True, help="Новый файл манифеста")
    run = commands.add_parser("run", help="Выполнить один сценарий в подключённой среде")
    run.add_argument("--scenario", type=Path, required=True, help="Файл сценария JSON v1.0")
    run.add_argument("--controller", default="scripted", help="Контроллер: scripted или llm (требует явную конфигурацию)")
    run.add_argument("--output", type=Path, required=True, help="Новый или пустой каталог результата")
    run.add_argument("--seed", type=int, default=None, help="Сохраняемый seed локального сценария")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "studio-preflight":
            ok = preflight(arguments.output)
            print(f"Studio discovery {'OK' if ok else 'ERROR'}. Play NOT RUN. {arguments.output}")
            return 0 if ok else 2
        report = run_scenario(arguments.scenario, arguments.output,
                              controller_kind=arguments.controller, seed=arguments.seed)
    except (ConfigurationError, ArtifactError, OSError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2
    print(f"Итог: {report['outcome']} ({report['reason']})")
    print(f"Среда: {report['environment_id']}; контроллер: {report['controller_kind']}; данные: {report['provenance']}")
    print(f"Действий: {report['actions_attempted']}, выполнено: {report['actions_succeeded']}")
    print(f"Журнал: {arguments.output / 'events.jsonl'}")
    print(f"Отчёт: {arguments.output / 'report.json'}")
    if report["outcome"] == "success":
        return 0
    return 2 if report["outcome"] in ("error", "not_run") else 1
