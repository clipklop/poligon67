# Состояние проекта

Дата: 15 декабря 2026 года, Москва.

**P67-002A / [#11](https://github.com/clipklop/poligon67/issues/11).** Локальная Ollama и консоль прошли приёмку на складе. Открыт [черновик PR #12](https://github.com/clipklop/poligon67/pull/12). [Отчёт и команды](docs/experiments/OLLAMA_INKLING_LOCAL.md) · [шесть журналов, отчёты, состояния и манифест](examples/warehouse-ollama/README.md) · [пять снимков Chrome](docs/experiments/OLLAMA_INKLING_LOCAL.md#снимки-экрана).

| Компонент | Состояние | Основание |
|---|---|---|
| Архитектура и визуальная концепция | Подготовлены | `docs/assets/architecture.svg`, исходный макет `design/` |
| SDD-пакет | Подготовлен; новые задачи имеют spec-first commits | Спецификация, FR/AC, технический план, tasks и JSON Schema |
| Spec Kit / Codex | Официальная интеграция 1.5.0, [PR #8](https://github.com/clipklop/poligon67/pull/8) готов по review | CLI, init и prerequisites проверены в CI и локально; конституция сохранена |
| Общий runtime / складской адаптер | P67-001 принят и включён в main | 28 тестов; actual run, 2 действия, 3 проверки |
| LLM-контроллер | AC-011 и LLM-AC-LIVE пройдены в интеграционной ветке | [#9](https://github.com/clipklop/poligon67/pull/9) и явное поле лимита в #11. Python 3.14.10, 56/56 тестов, 3/3 запуска Ollama |
| Визуальная консоль | VC-AC-009 и AC-013 пройдены в интеграционной ветке | [#10](https://github.com/clipklop/poligon67/pull/10) и проверка actual/llm в #11. Node.js 26.13.1, 19/19 тестов. Chrome 158, 1440 и 390 px |
| GSA67 / Roblox Studio | NOT RUN | Требуются локальный Studio MCP и согласованная тестовая сессия |
| Переносимость двух сред | NOT RUN | Нужны два работающих адаптера с одной версией ядра |

Репозиторий: [clipklop/poligon67](https://github.com/clipklop/poligon67), приватный. Открытые PR не означают, что их файлы уже находятся в main. Статус относится к ветке `feat/p67-002-ollama-local`, включающей открытые PR #8, #9, #10.

## Подтверждённые результаты

**M0 / P67-001.** [PR #6](https://github.com/clipklop/poligon67/pull/6) слит по одобрению владельца; main commit `c32ffee43ed6af36a9d740584887c1d4de5b1375`. Историческая локальная проверка: Python 3.12.16, 28 tests PASS. Исправлены два замечания независимого review: отправка действия после deadline и ссылка на несуществующее свидетельство. В main доступны [отчёт](docs/implementation/P67-001.md) и [actual scripted пример](examples/warehouse-baseline/README.md).

**Spec Kit / P67-007.** Версия 1.5.0 закреплена отдельно от runtime. Официальный init создал 28 файлов, в том числе 9 Codex skills. [CI текущего кода](https://github.com/clipklop/poligon67/actions/runs/49526358784) прошёл; независимое review не оставило блокирующих замечаний. После восстановления executor CLI, bootstrap и prerequisites повторно проверены локально. 13 защищённых документов не изменились; локальная копия восстановлена как явно обозначенный MCP snapshot, без фиктивного Git HEAD.

**LLM / P67-002.** Code commit `9cbb0d56b6bb679d0dc70eefa9ebf058eb8c900e`: [CI](https://github.com/clipklop/poligon67/actions/runs/49526927013) — Python 3.11 и 3.12, по 53 tests PASS (28 M0 + 25 новых). Независимое review проверило budgets, deadline, actor-visible prompt, provider/Decision validation и исправление escaped secret echo.

**Локальная приёмка / P67-002A.** На коммите `15e8185` Ollama 0.40.21 с `inkling-2-mini:26b-a5b-nvfp4` приняла Decision с json_schema и max_tokens. Для seeds 67, 68 и 69 у обоих контроллеров по 2 выполненных действия и 3 пройденные проверки на запуск. У LLM суммарно 6 вызовов в серии, отдельно 1 проба. Во всех трёх журналах модель сменила план с A на B, но меняла и идентификаторы подцелей. Результат ограничен одним сценарием склада.

**Консоль / P67-004.** В [CI #10](https://github.com/clipklop/poligon67/actions/runs/49527787597) прошли 18 тестов. В #11 добавлен тест причинных связей в реальных LLM-журналах. В Chrome через Playwright MCP проверены импорт, ошибки, графы, хронология, клавиатура и обе темы. При повторном просмотре запросов к среде не было.

## Продолжение

- Сверить [журналы и пять снимков](examples/warehouse-ollama/README.md) с отчётом по #11 при ревью. Повторный запуск Ollama не требуется.
- Провести независимое ревью и согласовать порядок слияния зависимых PR. Автор свой PR не сливает.
- P67-003 требует отдельного согласованного тестового места. Переносимость двух сред проверяется в P67-005.
