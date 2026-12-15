"""Запись общего конверта событий и сохранение фактических артефактов."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO
from uuid import uuid4

from ..validation import ConfigurationError


class ArtifactError(OSError):
    """Не удалось надёжно записать результат запуска."""


def prepare_output(path: Path) -> None:
    path = Path(path)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ConfigurationError("Каталог результатов должен отсутствовать или быть пустым")
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ArtifactError("Не удалось создать каталог результатов") from error


def write_json(path: Path, data: dict) -> None:
    try:
        with path.open("x", encoding="utf-8") as target:
            json.dump(data, target, ensure_ascii=False, indent=2, allow_nan=False)
            target.write("\n")
    except OSError as error:
        raise ArtifactError(f"Не удалось записать {path.name}") from error


class EventSink:
    def __init__(self, path: Path, run_id: str, environment_id: str, controller_kind: str):
        self.run_id = run_id
        self.output_dir = path.parent.resolve()
        self.source = {"environment_id": environment_id, "controller_kind": controller_kind}
        self.sequence = 0
        self.ids: set[str] = set()
        self.last_id: str | None = None
        try:
            self.file: TextIO = path.open("x", encoding="utf-8")
        except OSError as error:
            raise ArtifactError("Не удалось открыть журнал событий") from error

    def validate_evidence(self, refs: list[str]) -> None:
        for ref in refs:
            if ref.startswith("event:"):
                valid = ref[6:] in self.ids
            else:
                relative = Path(ref)
                resolved = (self.output_dir / relative).resolve()
                valid = (not relative.is_absolute() and ".." not in relative.parts
                         and resolved.is_relative_to(self.output_dir) and resolved.is_file())
            if not valid:
                raise ConfigurationError("Ссылка на свидетельство не ведёт к существующему событию или файлу run")

    def emit(self, event_type: str, payload: dict, *, actor_id: str | None = None,
             parent: str | None = None, evidence_refs: list[str] | None = None) -> str:
        if parent is not None and parent not in self.ids:
            raise ValueError("Родитель события не принадлежит уже записанному журналу")
        self.validate_evidence(evidence_refs or [])
        event_id = str(uuid4())
        event = {
            "schema_version": "1.0", "run_id": self.run_id, "actor_id": actor_id,
            "event_id": event_id, "parent_event_id": parent,
            "sequence": self.sequence + 1,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "type": event_type, "provenance": "actual", "source": self.source,
            "payload": deepcopy(payload), "evidence_refs": evidence_refs or [],
        }
        try:
            self.file.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            self.file.flush()
        except OSError as error:
            raise ArtifactError("Не удалось записать событие") from error
        self.sequence += 1
        self.ids.add(event_id)
        self.last_id = event_id
        return event_id

    def close(self) -> None:
        self.file.close()
