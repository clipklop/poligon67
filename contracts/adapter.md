# Контракт среды и управляющего цикла — v1.0

Статус: спецификация. Реализация считается принятой только по проверкам из `specs/001-agent-runtime/spec.md`. Все интерфейсы ниже синхронные для M0; сетевые реализации позже обязаны учитывать общий deadline.

## 1. Границы

`Runner` зависит от протоколов `EnvironmentAdapter`, `Controller`, `Evaluator` и `EventSink`. Фабрики адаптеров и контроллеров выбирает композиционный слой CLI. Ядро не импортирует складской модуль, Roblox API, пути Instance или предметные имена действий.

```python
class EnvironmentAdapter(Protocol):
    def validate(self, scenario: dict) -> None: ...
    def capabilities(self) -> dict: ...
    def reset(self, scenario: dict, seed: int | None = None) -> dict: ...
    def observe(self, actor_id: str) -> dict: ...
    def act(self, actor_id: str, action: dict) -> dict: ...
    def evaluation_snapshot(self) -> dict: ...

class Controller(Protocol):
    kind: str
    def decide(self, goal: dict, observation: dict,
               capabilities: dict, history: list[dict]) -> dict: ...

class Evaluator(Protocol):
    def validate(self, scenario: dict) -> None: ...
    def evaluate(self, run_id: str, snapshot: dict, scenario: dict) -> dict: ...
```

Это логические сигнатуры, а не требование использовать нетипизированные словари внутри Python. Допустимы dataclass и Protocol. Внешнее представление соответствует JSON-контрактам.

`validate` проверяет предметную конфигурацию до начала run, не изменяя среду. `evaluation_snapshot` — привилегированный метод для runner/evaluator; он не является действием или наблюдением контроллера. `Controller.kind` фиксирует тип источника решений (`scripted` в M0).

Каждый запуск получает новые экземпляры адаптера, контроллера и памяти. Конструктор/фабрика связывает адаптер с `run_id`. Доступ к `evaluation_snapshot()` предоставляется только runner/evaluator; этот метод не входит в capabilities, выдаваемые контроллеру. Возвращаемые observation, snapshot и result — независимые копии; их изменение вызывающей стороной не изменяет мир или кеш результатов.

## 2. Capabilities

Обязательные поля: `environment_id`, `adapter_version`, `supports_reset: true|false`, `supports_multi_actor: true|false`, `action_schemas` (словарь имя → JSON Schema аргументов), `observation_schema`.

В M0 склад объявляет `supports_reset=true`, `supports_multi_actor=false`. `allowed_actions` сценария пересекаются с объявленными capabilities. Неизвестные/повторяющиеся действия и неизвестные поля конфигурации отклоняются до первого выполнения. Наличие схемы в журнале не означает, что среда реализована.

## 3. Сценарий и доступные агенту сведения

`scenario.schema.json` задаёт общий конверт. `setup`, `goal.parameters`, `evaluation.checks[].parameters` и `perturbations[].parameters` дополнительно валидирует конкретный адаптер/оценщик до reset. Универсальный интерпретатор JSON Schema для runtime писать не требуется: в M0 достаточно явной валидации поддерживаемых структур, типов, диапазонов и лишних полей. Машинные схемы остаются совместимым внешним описанием.

Контроллеру передаются только `goal`, фильтрованные capabilities, текущий observation и история его собственных наблюдений/действий. Полный сценарий, setup, будущие perturbations, snapshot оценщика и результаты скрытых проверок ему не передаются. Наблюдаемые последствия изменения среды выдаются обычным observe.

`reset` разрешён только в изолированной тестовой сессии, создаёт состояние с revision=0, очищает идемпотентность и признаки сработавших изменений. Возвращает первый observation. Seed сохраняется в отчёте; одинаковый seed не является обещанием детерминизма Roblox или сетевой модели.

## 4. Команда и результат

`ActionRequest` соответствует `action.schema.json`. `action_id` — UUID, `idempotency_key` стабилен при повторной доставке **того же полного запроса**, `expected_revision` — ревизия наблюдения, на основании которого выбрана команда. `actor_id` передаётся отдельно и участвует в ключе кеша.

Порядок обработки:

1. Проверить идентичность повторной доставки по `(run_id, actor_id, idempotency_key)`. Полный запрос включает action_id, name, arguments, expected_revision.
2. Если полный запрос совпал, вернуть первоначальный результат с `duplicate=true`; состояние и revision не менять. Проверка выполняется **до** stale revision.
3. Если ключ уже занят другим запросом, вернуть `rejected / idempotency_conflict`, не заменяя исходный кеш.
4. Проверить известного actor, имя и аргументы действия, разрешение сценария и expected_revision. Ошибка — admission=`rejected`, status=`rejected`.
5. Принятая команда проходит предметные предусловия. Невыполнимое допустимое действие возвращает admission=`accepted`, status=`failed`. Успешное действие — admission=`accepted`, status=`succeeded`.
6. Кешировать терминальный результат первого корректно сформированного запроса, включая отклонение/отказ. Изменённый запрос после наблюдения получает новые action_id и idempotency_key.

`ActionResult` соответствует `action-result.schema.json`. `admission` показывает принятие команды, `status` — завершение исполнения. Принятие не является успехом цели. В sync v1 метод возвращает только терминальный результат; `pending`, асинхронный polling и отмена — последующее изменение версии контракта, их нельзя имитировать успешным ответом.

Общие коды: `ok`, `unknown_actor`, `invalid_action`, `invalid_arguments`, `stale_observation`, `idempotency_conflict`. Предметные коды склада: `parcel_unavailable`, `not_holding_parcel`, `cell_occupied`, `cell_not_allowed`. Коды — открытый предметный словарь; ядро опирается на status, а не перечисляет складские причины.

Успешная мутация повышает revision ровно на 1. Управляемое изменение после pickup входит в ту же атомарную транзакцию. `wait`, duplicate, failed и rejected не меняют revision. При сбое в середине операции адаптер обязан оставить состояние целым либо явно завершить run с adapter_error; молчаливый повтор не допускается.

## 5. Склад v1

Действия и строгие аргументы:

| Имя | Аргументы | Эффект |
|---|---|---|
| `pickup` | `{"parcel_id":"parcel-1"}` | Взять целевой груз из dock, если руки свободны |
| `place` | `{"parcel_id":"parcel-1","cell_id":"A"}` | Разместить удерживаемый груз в разрешённой свободной ячейке |
| `wait` | `{}` | Получить no-op результат; действие расходует бюджет |

Неизвестные ключи аргументов, неправильные типы и несуществующие идентификаторы отклоняются. Операций удаления чужого груза, произвольного изменения мира и обхода ограничений нет.

Observation data содержит `parcel: {id, location}`, `holding: null|parcel_id`, `cells: {cell_id: null|cargo_id}`. `location` равен `dock`, `held` или `cell:<cell_id>`. Поля являются согласованными представлениями одного мира, а не независимыми копиями груза.

В поставляемом сценарии A и B свободны на старте. После первого успешного pickup один раз срабатывает управляемая perturbation: A занимает `foreign-cargo-1`. После этого observe показывает занятую A. Это тестовое изменение условий; его запрещено описывать как случайно найденный дефект.

Сценарный baseline сначала планирует pickup → place(A). По новому observation меняет план на place(B), если A занята, B свободна и B явно разрешена целью. Если нет допустимой ячейки, останавливается с `controller_stopped`; runner не объявляет успех. Baseline является предметным контроллером, а не частью generic runner и не LLM.

Оценщик проверяет:

- Целевой груз помещён в A либо в разрешённую B, причём fallback разрешён только при занятой A; руки пусты.
- В мире существует ровно одно физическое положение целевого груза, и индексы location/holding/cells согласованы.
- Чужие грузы из setup и управляемых изменений сохранили свои места. История разрешённых системных изменений известна только оценщику.

## 6. Решение контроллера

Decision имеет один из вариантов:

- Действие: `{"kind":"action","name":"pickup","arguments":{...},"reason":"...","plan":[{"id":"pick","label":"Взять груз","status":"planned"},...]}`.
- Остановка: `{"kind":"stop","reason":"Нет разрешённого свободного места","plan":[...]}`.

Runner назначает action_id/idempotency_key/revision; контроллер не может выдать системный вызов произвольного выполнения кода. `reason` — краткая связь видимого факта с действием, без скрытых рассуждений модели. Plan — отображаемые подцели; статусы `planned`, `active`, `succeeded`, `failed`, `cancelled`. Контроллер должен использовать стабильные id подцелей в пределах run. Изменение цели или ветви фиксируется `plan.revised`; простое завершение шага не требуется выдавать за перепланирование.

До LLM-этапа controller_kind всегда `scripted`. Нельзя переименовать baseline в llm или подставить заранее записанный ответ модели в actual run.

## 7. Независимая оценка и завершение

Evaluator возвращает `goal_achieved: bool`, `invariants_hold: bool`, `checks: [{id, passed, message, evidence_refs}]`. Источник — snapshot и правила, не Decision, reason или сообщение модели «готово». Runner проверяет инварианты после действий и финальную цель перед завершением. Финальные check-события публикуются один раз; промежуточное «цель ещё не достигнута» не является найденным дефектом.

Терминальные исходы:

| outcome | reason (базовый словарь) | Значение |
|---|---|---|
| `success` | `goal_reached` | Цель и инварианты подтверждены в пределах бюджета |
| `invariant_violation` | `invalid_state` | Нарушено предметное правило |
| `incomplete` | `controller_stopped` | Контроллер остановился без достижения цели |
| `budget_exceeded` | `action_budget`, `time_budget`, `model_budget` | Лимит исчерпан |
| `error` | `adapter_error`, `controller_error`, `artifact_error`, `configuration_error` | Техническая ошибка |
| `not_run` | `provider_unconfigured`, `environment_unavailable` | Фактическое исполнение не начиналось |

Приоритет после возврата операции: нарушение инвариантов → истёкший deadline → подтверждённая цель → исчерпанный action/model бюджет → продолжение/остановка. Цель, достигнутая последним разрешённым действием до deadline, означает success, а не action_budget.

`max_actions` считает уникальные отправленные действия, в том числе failed/rejected/wait; техническая повторная доставка того же idempotency_key не создаёт нового решения и нового пункта счётчика. Неограниченных автоматических retry нет. `max_seconds` измеряется монотонными часами от начала reset; проверка до и после каждого внешнего вызова. Sync runner M0 не обещает принудительно прерывать произвольный зависший Python-код; локальные операции ограничены, сетевой timeout — обязанность адаптеров M1/M2. `max_model_calls=0` валиден для baseline.

Ошибка аргументов до старта печатается явно и завершает CLI ненулевым кодом; нельзя записать success. Неуспех после создания run сохраняет журнал/отчёт, если файловая система доступна. При невозможности записи — явная ошибка и ненулевой exit; не сообщать о несуществующем артефакте.

## 8. События JSONL

`event.schema.json` проверяет **конверт**, не все предметные payload. Каждый emitter дополнительно соблюдает следующую таблицу. Для каждой строки — один JSON-объект UTF-8. Последовательность начинается с 1, без пропусков и дублей внутри run. `event_id` уникален; parent_event_id либо null, либо уже записанное событие этого run. timestamp — UTC ISO 8601; длительность считают монотонными часами, а не разностью wall-clock.

| type | Обязательное содержимое payload |
|---|---|
| `run.started` | scenario_id, scenario_version, scenario_sha256, core_version, adapter_version, seed, budgets, controlled_perturbations |
| `observation.received` | `observation` по observation.schema.json |
| `plan.created`, `plan.revised` | plan (массив подцелей), reason, observation_event_id; для revised также previous_plan_event_id |
| `action.started` | action по action.schema.json, observation_event_id |
| `action.finished` | result по action-result.schema.json со status=succeeded |
| `action.failed` | result по action-result.schema.json со status=failed или rejected |
| `memory.updated` | summary, source_event_ids; необязательное событие M0 |
| `check.passed`, `check.failed` | check_id, passed, message, evidence_refs |
| `run.finished` | outcome, reason, actions_attempted, actions_succeeded, duration_seconds, model_calls, tokens, cost |

Для action.finished/failed parent — соответствующий action.started; для следующего observation parent — результат действия; для плана — observation; для checks — последний observation; для run.finished — последний check либо последнее существующее событие. Первая запись run.started имеет parent=null. run.finished — ровно одна последняя запись начатого run.

`actor_id` null у run/check событий, actor сценария у наблюдений, планов и действий. `provenance=actual` означает реально выполненные переходы среды; `synthetic` означает вручную созданную/сгенерированную демонстрационную трассу. Реальный локальный симулятор с тестовым изменением остаётся actual, но source.environment_id=`warehouse`, controller_kind=`scripted`, а controlled_perturbations раскрываются явно.

`evidence_refs` — ссылки вида `event:<UUID>` или относительные пути к существующим артефактам run. Ссылки не должны указывать на придуманный скриншот. Для первых событий допустим пустой список. Внутренние/секретные URL, ключи провайдеров и персональные данные не включаются. Console рассматривает данные журнала как текст, не исполняет HTML/JS из payload.

## 9. Отчёт и артефакты

Каталог запуска содержит `events.jsonl` и `report.json` по report.schema.json. CLI не перезаписывает непустой каталог. `scenario_sha256` вычисляют от исходных байтов файла сценария; core_version и adapter_version берут из запускаемого кода. Неизвестные git/model/environment версии явно помечают, не выдумывают.

Для baseline model_calls=0, tokens=null, cost=null: потребление токенов/стоимость не измерялись и не представляются как достижение. В LLM-режиме только фактическая информация провайдера; при её отсутствии — null. В отчёте допустима duration_seconds actual-симулятора, это не показатель производительности Roblox.

Если выбран llm, но провайдер не настроен, допустим preflight-отчёт not_run с artifacts.events=null, пустыми checks и явной причиной. Создавать фиктивные actual-события исполнения нельзя. Если команда просто не поддерживается M0, CLI сообщает, что controller отсутствует; M0 не обязан уже реализовать этот preflight-отчёт.

Exit: 0 — success; 1 — начатый run завершился incomplete/budget_exceeded/invariant_violation; 2 — неверная конфигурация, error или not_run. stdout содержит итог и пути к действительно записанным файлам.

## Опциональный предел времени внешнего адаптера

После validate и до reset runner один раз вызывает `bind_deadline(deadline, clock)`, если адаптер поддерживает метод. deadline равен started + max_seconds, clock — тот же монотонный источник времени. Привязка не выполняет I/O. Адаптер ограничивает и отправку, и ожидание оставшимся временем, включая итоговое чтение. Неопределённый эффект прерывает запуск с adapter_error и запрещает повтор. Если свежий снимок недоступен, прежнее состояние не выдаётся за финальное. Локальный склад не требует такого метода. Форматы сообщений v1 не меняются.

При stop runner повторно читает evaluation_snapshot и применяет обычный приоритет итогов. Для GSA67 после подтверждения доставки адаптер допускает до восьми дополнительных чтений фактов с паузой до 250 мс каждое, в пределах общего deadline и одного запуска. Дальнейшие команды среде запрещены. Проверки выплаты остаются у независимого оценщика.

Адаптер сообщает об исчерпании общего времени через RunDeadlineExceeded только при известном состоянии команды. До передачи команды это отказ time_budget. Если после действия свежий снимок недоступен из-за общего deadline, итог — budget_exceeded/time_budget без устаревших state.json и checks. Локальный TimeoutError и неопределённый эффект команды остаются ошибками адаптера.
