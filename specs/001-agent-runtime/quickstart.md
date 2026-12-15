# Quickstart — первый рабочий срез

**Статус:** P67-001 реализован и принят в PR #6. Команды проверены локально и в GitHub Actions; фактические результаты находятся в `docs/implementation/P67-001.md`.

## Окружение

Python 3.11+. Для M0 не нужны ключ модели, интернет, Roblox Studio или GPU. Runtime — стандартная библиотека; пакет расположен прямо в репозитории и запускается без установки. Команды выполняются из корня репозитория. Виртуальное окружение необязательно, но при желании его можно создать:

```bash
python -m venv .venv
source .venv/bin/activate
python -m unittest discover -s tests -v
```

На Windows активация отличается: `.venv\Scripts\Activate.ps1`. Команда запуска не должна требовать `pip install`, настройки PYTHONPATH или скрытого скачивания зависимостей.

## Первый запуск

```bash
python -m poligon67 run \
  --scenario scenarios/warehouse-transfer.json \
  --controller scripted \
  --output artifacts/run-001 \
  --seed 67
```

Ожидается после реализации:

- В реально созданном мире агент берёт parcel-1; управляемое изменение занимает A; baseline пересматривает план и кладёт груз в B.
- Создаются `artifacts/run-001/events.jsonl` и `artifacts/run-001/report.json`.
- Успешный процесс возвращает 0; report outcome=success, controller_kind=scripted, environment_id=warehouse, provenance=actual.
- Model calls равны 0, tokens/cost равны null. Это работающий симулятор и сценарный контроллер; LLM и Roblox этим запуском не проверяются.

Повторять команду с новым output-каталогом, например `artifacts/run-002`. Переиспользование непустого каталога должно вызвать понятную ошибку, а не затереть прошлые результаты.

## Проверка отчёта

```bash
python -m json.tool artifacts/run-001/report.json
```

Проверьте outcome/reason, версии и SHA256 сценария, source/provenance, счётчики и controlled_perturbations. Журнал должен заканчиваться run.finished и содержать независимые check-события. Показанное controlled изменение не считается найденной ошибкой среды.

## Негативные проверки

Unittest должен покрывать занятые A/B, max_actions=1, stale revision, повтор и конфликт idempotency key, неизвестное действие, ложную самооценку успеха, изоляцию run и сбой адаптера. Для времени используйте управляемые часы; не добавляйте реальные многосекундные ожидания только ради теста.

Завершение по бюджету/невыполненной цели возвращает 1; конфигурационная/техническая ошибка или not_run — 2. Артефакты неуспешного **начатого** run сохраняются при доступной файловой системе.

## Следующие режимы

LLM provider, Studio MCP и импорт JSONL в консоль — M1/M2/M3. Пока этап не реализован и проверен, его статус planned/not_run. Не добавляйте в документацию команду с выдуманным ключом, моделью или именем Studio tool. Фактическую настройку внесите после preflight и отдельного real run.
