# Состояние «Полигон 67»

Дата: 15 декабря 2026 года, Москва.

**Принято владельцем и включено в main:** PR [#12](https://github.com/clipklop/poligon67/pull/12) вместе с историей #8, #9 и #10. Merge commit `de9e13b6fd6a8ae5650568ead006715a8744af4f`. [Независимое ревью](https://github.com/clipklop/poligon67/pull/12#pullrequestreview-6350805242) не выявило блокирующих ошибок. Неблокирующее замечание к CI исправлено в `ddc087698dbc9310a12fe39d6b36b3e0de0ee257`.

**Текущий результат.** [Серия mvp-01](docs/experiments/PORTABILITY_MVP.md) на `5e0f539` дала 3/3 scripted и 3/3 llm на складе. Все шесть попыток GSA67 остались NOT RUN. [Видео](examples/portability/demo/demo.mp4) и [черновик заявки](docs/experiments/AI_HORIZONS.md) готовы. Ничего не подано.

| Компонент | Состояние | Основание |
|---|---|---|
| Официальный Spec Kit | Принят, включён в main | CLI 1.5.0, официальная Codex integration, bootstrap/prerequisites и сохранность документов проверены |
| Общий runtime / склад | P67-001 принят через #6 | Actual scripted run; независимый evaluator; исходные 28 тестов |
| LLM controller / Ollama | P67-002 и P67-002A приняты | 56 runtime tests; 3/3 LLM runs, 6 model calls в серии |
| Визуальная консоль | P67-004 принят | 19 Node tests; опубликованная приёмка Chrome и пять снимков |
| GSA67 / Studio | T014 выполнена, T015 частично, T016 NOT RUN | [Отчёт и блокер](docs/implementation/P67-003.md) • два облачных лобби, нет изолированного города и связанной квитанции |
| Переносимость двух сред | AC-014 NOT RUN | PE-AC-006 пройден для одной среды. [12 слотов](examples/portability/manifest.json), 6 начаты и завершены |

## Принятые результаты и проверки

[Отчёт Ollama](docs/experiments/OLLAMA_INKLING_LOCAL.md) и [исходные артефакты](examples/warehouse-ollama/README.md) сохраняют происхождение измерений. Локальная Ollama 0.40.21, `inkling-2-mini:26b-a5b-nvfp4`; runtime commit серии `15e8185`. Seeds 67, 68 и 69: LLM 3/3, scripted 3/3, по два действия и три проверки на запуск. Суммарно 6 вызовов / 16 432 provider-reported токена для LLM-серии; предварительная проба учитывается отдельно. Стоимость неизвестна.

Независимое ревью восстановило точные файлы HEAD `e4de835` через GitHub MCP и выполнило 56 runtime tests, 19 console tests и 2 artifact checks. Проверка сохранённых артефактов не является повторной генерацией на ПК. Визуальные снимки проверены; динамическая Chrome-приёмка документирована локальным исполнителем.

CI после исправления `ddc0876`: [Runtime checks](https://github.com/clipklop/poligon67/actions/runs/49538567349), [Console checks](https://github.com/clipklop/poligon67/actions/runs/49538566554), [Spec Kit setup](https://github.com/clipklop/poligon67/actions/runs/49538566671) — SUCCESS на проверенном HEAD. Runtime checks теперь вызывают существующий валидатор артефактов; изменения Ollama events.jsonl запускают Console checks.

Во всех трёх LLM-журналах исходный план A пересмотрен на B после наблюдения занятого A. При seed 67 модель назвала подцель A failed без отправки place(A); это заявленный моделью статус, отдельно от результата действий. Три повтора одного сценария не доказывают качество модели или переносимость на Roblox.

[PR #13](https://github.com/clipklop/poligon67/pull/13) содержит P67-003. Зависимый [PR #14](https://github.com/clipklop/poligon67/pull/14) содержит P67-005. Обе ветки переданы на ревью.

## Следующая поставка

Доступная часть P67-005 проверена. Для AC-012 нужны согласованный тестовый город и связанное доказательство выплаты. Правила возобновления приведены в отчёте P67-003.
