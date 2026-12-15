"""Инициализация закреплённого Spec Kit с сохранением документов проекта."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

VERSION = "1.5.0"
ROOT = Path(__file__).resolve().parents[1]
SKILLS = ("constitution", "specify", "plan", "tasks", "analyze", "implement", "converge")


def main() -> int:
    parser = argparse.ArgumentParser(description="Подключить официальный Spec Kit к Полигон 67")
    parser.add_argument("--ignore-agent-tools", action="store_true",
                        help="Для CI: создать интеграцию без установленного Codex")
    parser.add_argument("--export", action="store_true",
                        help="Вывести только созданные файлы интеграции для переноса из CI")
    args = parser.parse_args()
    executable = shutil.which("specify")
    if executable is None:
        raise SystemExit("Сначала установите: uv tool install specify-cli==1.5.0")
    version = subprocess.run([executable, "version"], cwd=ROOT, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)
    print(version.stdout, end="")
    if re.search(r"(?<![0-9.])1\.5\.0(?![0-9.])", version.stdout) is None:
        raise SystemExit("Ожидался specify-cli 1.5.0; используйте закреплённую версию")
    protected = [ROOT / name for name in (
        "AGENTS.md", "README.md", "CODEX_CONTINUE.md", ".specify/memory/constitution.md")]
    protected += [p for p in (ROOT / "specs").rglob("*") if p.is_file()]
    before = {p: p.read_bytes() for p in protected if p.is_file()}
    command = [executable, "init", "--here", "--force", "--non-interactive",
               "--integration", "codex", "--integration-options=--skills",
               "--script", "sh"]
    if args.ignore_agent_tools:
        command.append("--ignore-agent-tools")
    result = subprocess.run(command, cwd=ROOT, check=False)
    changed = [p for p, content in before.items() if not p.is_file() or p.read_bytes() != content]
    for path in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(before[path])
    if changed:
        raise SystemExit("Защищённые документы были изменены CLI и восстановлены; проверьте diff")
    if result.returncode:
        return result.returncode
    for name in SKILLS:
        if not (ROOT / ".agents" / "skills" / ("speckit-" + name) / "SKILL.md").is_file():
            raise SystemExit("Не найден официальный skill: " + name)
    manifest = {
        "specify_cli": VERSION,
        "integration": "codex",
        "script": "sh",
        "protected_files": len(before),
        "protected_sha256": {
            p.relative_to(ROOT).as_posix(): hashlib.sha256(content).hexdigest()
            for p, content in before.items()
        },
        "required_skills": list(SKILLS),
    }
    print("P67_INIT_OK:" + json.dumps(manifest, ensure_ascii=False))
    if args.export:
        files = []
        for directory in (ROOT / ".specify", ROOT / ".agents" / "skills"):
            files.extend(p for p in directory.rglob("*") if p.is_file())
        codex_config = ROOT / ".codex" / "config.toml"
        if codex_config.is_file():
            files.append(codex_config)
        total = 0
        for path in sorted(set(files)):
            if path in before or path.is_symlink() or "__pycache__" in path.parts:
                continue
            raw = path.read_bytes()
            if len(raw) > 250_000:
                raise SystemExit("Слишком большой файл интеграции: " + path.name)
            total += len(raw)
            if total > 5_000_000:
                raise SystemExit("Превышен лимит экспорта интеграции")
            record = {
                "path": path.relative_to(ROOT).as_posix(),
                "mode": "100755" if path.stat().st_mode & stat.S_IXUSR else "100644",
                "content": raw.decode("utf-8"),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            print("P67_FILE:" + json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
