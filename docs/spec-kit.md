# Spec Kit 1.5.0 и Codex

## Что подключено

Официальный `specify-cli==1.5.0`, интеграция `codex` в формате skills, Bash-скрипты и стандартный SDD workflow. Файлы созданы настоящей командой `specify init`; источник — пакет PyPI, который указан официальной документацией как поддерживаемый канал.

- `.agents/skills/speckit-*/SKILL.md` — девять стандартных skills.
- `.specify/scripts/bash/` — официальные служебные скрипты.
- `.specify/templates/` — шаблоны требований, плана, задач и checklist.
- `.specify/integration.json`, `init-options.json`, manifests и workflow — версия и настройки интеграции.
- `requirements-spec-kit.txt` — закреплённая версия инструмента разработки.

CLI установлен в рабочей среде агента и отдельно проверен в GitHub Actions. На другом компьютере CLI устанавливается отдельно; файлы интеграции приезжают с клоном репозитория.

## Установка на компьютере разработчика

Из корня проекта:

```bash
uv tool install specify-cli==1.5.0
specify version
```

Если установлена другая версия, закрепить выбранную:

```bash
uv tool install --force specify-cli==1.5.0
```

Для работы skills нужен установленный Codex CLI. В его чате команды вызываются с `$`, например `$speckit-analyze`; это не команды Bash.

## Продолжение существующей спецификации

Наши ветки используют собственные названия, поэтому контекст фичи удобно задавать явно:

```bash
export SPECIFY_FEATURE_DIRECTORY=specs/001-agent-runtime
export SPECIFY_FEATURE_NO_PERSIST=1
codex
```

В чате Codex можно выполнить `$speckit-analyze` для указанной спецификации. Для новых этапов выбрать соответствующий каталог: `specs/002-llm-controller` или `specs/004-trace-console`, когда их ветки доступны. Принятая конституция находится в `.specify/memory/constitution.md`; проектные инструкции — в `AGENTS.md` и `CODEX_CONTINUE.md`.

## Повторная инициализация

Сначала сохранить текущие изменения Git. Затем:

```bash
python3 tools/bootstrap_spec_kit.py
```

Скрипт проверяет версию CLI и вызывает официальный init с `--here --force --non-interactive --integration codex --integration-options=--skills --script sh`. До запуска сохраняет защищённые документы в памяти, после сравнивает байты. Если init изменит их, скрипт восстановит содержимое и сообщит об ошибке. Проверяются AGENTS, README, CODEX_CONTINUE, конституция и уже существующие файлы specs.

В CI используется `--ignore-agent-tools`: это штатный параметр для генерации файлов без установленного Codex. Инициализация не выполняет запросы модели. Скрипт не устанавливает CLI самостоятельно и не запускает агентную разработку.

## Проверка

[GitHub Actions 49524057925](https://github.com/clipklop/poligon67/actions/runs/49524057925) подтвердил версию 1.5.0, успешный официальный init, наличие стандартных skills и сохранность 13 существующих документов. Сгенерированы 28 файлов интеграции. Служебные manifests содержат время установки, поэтому при повторе временные метки могут отличаться.

Точная копия лицензии исходного инструмента: [Spec Kit MIT License](../third_party/spec-kit-LICENSE.txt). Собственные документы проекта продолжают описывать фактическую готовность продукта.

## Первичные источники

- [Релиз v1.5.0](https://github.com/github/spec-kit/releases/tag/v1.5.0).
- [Официальная установка](https://github.github.com/spec-kit/installation.html).
- [Внедрение в существующий проект](https://github.github.com/spec-kit/how-to/existing-projects.html).
- [Интеграция Codex](https://github.github.com/spec-kit/integrations/codex.html).
