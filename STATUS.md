# Состояние проекта

Дата: 15 декабря 2026 года, Москва.

**Текущий выбор владельца:** локальная Ollama и установленная на его ПК `inkling-2-mini`. Задание подготовлено для локального Codex: [локальная приёмка](docs/codex/OLLAMA_LOCAL_ACCEPTANCE.md). Доступ к ПК/модели и фактический inference ещё не проверены.

| Компонент | Состояние | Основание |
|---|---|---|
| Архитектура и визуальная концепция | Подготовлены | `docs/assets/architecture.svg`, исходный макет `design/` |
| SDD-пакет | Подготовлен; новые задачи имеют spec-first commits | Спецификация, FR/AC, технический план, tasks и JSON Schema |
| Spec Kit / Codex | Официальная интеграция 1.5.0, [PR #8](https://github.com/clipklop/poligon67/pull/8) готов по review | CLI, init и prerequisites проверены в CI и локально; конституция сохранена |
| Общий runtime / складской адаптер | P67-001 принят и включён в main | 28 тестов; actual run, 2 действия, 3 проверки |
| LLM-контроллер | Код и review готовы, [draft PR #9](https://github.com/clipklop/poligon67/pull/9) | 53 tests на Python 3.11/3.12; реальный provider run NOT RUN |
| Визуальная консоль | Код и review готовы, [draft PR #10](https://github.com/clipklop/poligon67/pull/10) | 18 Node tests; actual fixture; Browser UI gate NOT RUN |
| GSA67 / Roblox Studio | NOT RUN | Требуются локальный Studio MCP и согласованная тестовая сессия |
| Переносимость двух сред | NOT RUN | Нужны два работающих адаптера с одной версией ядра |

Репозиторий: [clipklop/poligon67](https://github.com/clipklop/poligon67), приватный. Открытые PR не означают, что их файлы уже находятся в main. Этот статус подготовлен в ветке PR #8.

## Подтверждённые результаты

**M0 / P67-001.** [PR #6](https://github.com/clipklop/poligon67/pull/6) слит по одобрению владельца; main commit `c32ffee43ed6af36a9d740584887c1d4de5b1375`. Историческая локальная проверка: Python 3.12.16, 28 tests PASS. Исправлены два замечания независимого review: отправка действия после deadline и ссылка на несуществующее свидетельство. В main доступны [отчёт](docs/implementation/P67-001.md) и [actual scripted пример](examples/warehouse-baseline/README.md).

**Spec Kit / P67-007.** Версия 1.5.0 закреплена отдельно от runtime. Официальный init создал 28 файлов, в том числе 9 Codex skills. [CI текущего кода](https://github.com/clipklop/poligon67/actions/runs/49526358784) прошёл; независимое review не оставило блокирующих замечаний. После восстановления executor CLI, bootstrap и prerequisites повторно проверены локально. 13 защищённых документов не изменились; локальная копия восстановлена как явно обозначенный MCP snapshot, без фиктивного Git HEAD.

**LLM / P67-002.** Code commit `9cbb0d56b6bb679d0dc70eefa9ebf058eb8c900e`: [CI](https://github.com/clipklop/poligon67/actions/runs/49526927013) — Python 3.11 и 3.12, по 53 tests PASS (28 M0 + 25 новых). Независимое review проверило budgets, deadline, actor-visible prompt, provider/Decision validation и исправление escaped secret echo. Mock transport и fake HTTP connections не подтверждают качество или доступность модели. AC-011 / LLM-AC-LIVE открыт: выбрана Ollama / inkling-2-mini на ПК пользователя; точное имя и локальный endpoint проверит Codex. Настоящие вызовы из текущей сессии не выполнялись.

**Консоль / P67-004.** Code commit `8b9f11e1d98cb02b86ec2801a5452f9779be7d2d`: [CI](https://github.com/clipklop/poligon67/actions/runs/49527787597) — 18 tests PASS. Review кода не выявило блокеров; отдельно выполнены 8 синтетических compatibility cases LLM и отклонены 5 некорректных форм метрик. Эти проверки не прибавлены к числу постоянных CI tests. Браузерный gate остаётся открытым: extension не имеет originating context, cloud Browser не разрешает file URL, локальный HTTP-путь из него недоступен. Полный интерфейс визуально не подтверждён.

## Продолжение

- Принять PR #8 в соответствии с правилом независимого слияния.
- Для PR #9 выполнить задание локальной Ollama: подтвердить exact tag/digest, исправить явный выбор token-limit field, выполнить реальный запуск и сохранить outcome/артефакты.
- Для PR #10 пройти импорт, шаги/replay, клавиатуру и узкий layout в доступном браузере.
- P67-003 и P67-005 продолжать после проверки доступа к тестовому Roblox Studio. Не выдавать складской baseline за игровую интеграцию.

Подробные задания и текущие ветки: [передача агенту](docs/agent-handoff.md). Заявка на конференцию автоматически не отправлялась.
