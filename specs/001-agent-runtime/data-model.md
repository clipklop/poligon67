# Модель данных — 001

Каноническая машинная форма находится в `contracts/*.schema.json`. Этот файл объясняет связи и инварианты, которые JSON Schema конверта не может проверить самостоятельно.

## Сущности

| Сущность | Ключ | Содержание и срок жизни |
|---|---|---|
| Scenario | scenario_id + scenario_version | Goal, setup, permissions, checks, budgets, controlled perturbations. SHA256 конкретных исходных байтов фиксирует run. |
| Run | UUID run_id | Один actor, один scenario, свежие component instances, версия ядра и адаптера. |
| Observation | run_id + actor_id + revision | Только видимые сведения; independent copy. Повторный observe без мутации может иметь ту же revision. |
| ActionRequest | UUID action_id | Name/arguments, expected_revision, idempotency_key. Retry использует полный исходный request. |
| ActionResult | action_id | Admission, terminal status, reason code, revision после действия, duplicate, evidence. |
| Plan | run_id + plan event | Стабильные id подцелей, статусы и короткое основание. Версии связаны previous_plan_event_id. |
| Event | UUID event_id | Envelope + типизированный по таблице payload; sequence уникален в run. |
| Evaluation | run_id + момент проверки | Goal/invariants + проверки по истинному snapshot; не самооценка policy. |
| RunReport | run_id | Итог, counts, duration, версии, provenance, ограничения, пути артефактов. |

`actor_id` сейчас один, но присутствует в контрактах для будущих сред. Наличие поля само по себе не означает поддержку нескольких участников.

## Состояние склада

```json
{
  "revision": 0,
  "parcel": {"id": "parcel-1", "location": "dock"},
  "holding": null,
  "cells": {"A": null, "B": null}
}
```

Внутри адаптера дополнительно хранятся idempotency cache, triggered perturbations и evaluator-only protected cargo ledger. Эти поля отсутствуют в Observation.data.

После успешного pickup: location=held, holding=parcel-1; управляемое изменение помещает foreign-cargo-1 в A; revision=1. После place(B): location=cell:B, holding=null, cells.B=parcel-1; revision=2. Это два действия с реальным изменением состояния, а не две заранее записанные реплики.

При изменении состояния все связанные индексы обновляются атомарно. Conservation означает ровно одно физическое положение целевого груза плюс согласованность location с holding/cells. Чужой груз не удаляется. Тестовый evaluator обязан выявлять несогласованную копию/потерю.

## Переходы действия

Валидный новый request → permission/revision check → accepted → succeeded либо failed. Невалидный request → rejected, без предметного изменения. В sync v1 accepted и terminal статус возвращаются вместе, но остаются разными полями. Technical duplicate возвращает исходный result с duplicate=true и не выполняет действие повторно.

Кеш привязан к run/actor/key. Полный request является fingerprint: исправленный аргумент или expected_revision требует нового action_id/key. Несовпадающий запрос со старым ключом вызывает idempotency_conflict и не заменяет исходный результат.

## Переходы запуска

Создание и валидация конфигурации → reset → наблюдение → решение → действие → результат → новое наблюдение/оценка → следующее решение либо терминальный исход. Каждый начатый run имеет единственный run.finished. Report совпадает с последним событием по outcome/reason/counters.

Жизненный цикл artifact writer не зависит от того, удалось ли достичь цели: неуспешные попытки сохраняются. Невозможность записи является отдельной явной ошибкой. Непустой output нельзя молча перезаписать.

## Время и происхождение

Timestamp нужен для порядка просмотра, duration — из monotonic clock. Sequence, а не timestamp, задаёт строгий порядок внутри run. Разность timestamp не подменяет измерение длительности при переводе часов.

Provenance и controller kind независимы:

| provenance | controller_kind | Значение |
|---|---|---|
| actual | scripted | Реальный локальный baseline run |
| actual | llm | Реальный run с вызовами модели |
| synthetic | scripted или llm | Демонстрационные данные; подпись не утверждает фактический вызов модели |

Real simulation и реальная Roblox-сессия различаются source.environment_id. Для модели название/настройки добавляются в согласованную будущую версию metadata; неизвестные значения не угадываются.

## Причинные ссылки

Action.started указывает на observation, результат — на action.started, следующий observation — на результат, revised plan — на новое observation и предыдущий plan event. Check evidence ссылается на имеющийся event или существующий artifact. Внутренние ссылки всегда принадлежат тому же run и указывают на уже записанные события; они не должны образовывать циклы.

Схемы JSON проверяют типы и форму. Соответствие counts, порядка, foreign refs, пар action/result, уникальности IDs и согласованность состояния проверяется runtime/тестами отдельно.
