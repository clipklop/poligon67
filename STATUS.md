# Состояние «Полигон 67»

Дата: 15 декабря 2026 года, Москва.

**Принято владельцем и включено в main:** цепочка PR [#13](https://github.com/clipklop/poligon67/pull/13), [#14](https://github.com/clipklop/poligon67/pull/14) и [#15](https://github.com/clipklop/poligon67/pull/15), вместе с ранее принятой историей проекта. Merge commit `2c64e3d9fa61133e1a21009deb340956f47c2856`. [Повторное независимое ревью](https://github.com/clipklop/poligon67/pull/15#pullrequestreview-6353862844) — READY на проверенном HEAD `3bb33fc2771e960b915ead3d38df8aff9a79fdff`.

**Текущий результат.** В [серии mvp-02](docs/experiments/MVP_02.md) 12 из 12 запусков на складе и в GSA67 завершились успешно. Измерения выполнены на HEAD `60af178` с исходниками runtime `371425e`: обе стратегии прошли по три испытания в каждой среде. LLM сделала 18 вызовов, Ollama сообщила о 54 033 токенах. Цена неизвестна. [Видео](examples/portability/mvp-02/demo/episodes.mp4) и [черновик заявки](docs/experiments/AI_HORIZONS.md) готовы. Ничего не подано.

| Компонент | Состояние | Основание |
|---|---|---|
| Официальный Spec Kit | Принят, включён в main | CLI 1.5.0, официальная Codex integration, bootstrap/prerequisites и сохранность документов проверены |
| Общий runtime / склад | P67-001 принят через #6 | Actual scripted run; независимый evaluator; исходные 28 тестов |
| LLM controller / Ollama | P67-002 и P67-002A приняты | 56 runtime tests; 3/3 LLM runs, 6 model calls в серии |
| Визуальная консоль | P67-004 принят | 19 Node tests; опубликованная приёмка Chrome и пять снимков |
| GSA67 / Studio | P67-003 принят в main; AC-012 пройден локально | [Один Player в Memory, дневная и ночная выплата](docs/implementation/P67-003.md) |
| Переносимость двух сред | P67-005 принят в main; AC-014 пройден в пределах двух сценариев | [Реестр 12 запусков](examples/portability/mvp-02/manifest.json) и [проверка хешей](examples/portability/mvp-02/verify.py) |

В отдельной [диагностике](examples/gsa67/bcc9ae2/tuning.json) две доставки и четыре ошибки перемещения. Эпизоды не заменялись. Ранее в [mvp-01](docs/experiments/PORTABILITY_MVP.md) доступ был только к складу. Результаты этой серии не смешаны с mvp-02. На проверенном HEAD `3bb33fc` прошли 76 Python-тестов, 21 тест консоли и 10 проверок сохранённых серий: 2 для warehouse-ollama, 4 для mvp-01 и 4 для mvp-02. В браузере просмотрены журналы всех измеряемых запусков.

Push CI принятого main `2c64e3d`: [Runtime checks](https://github.com/clipklop/poligon67/actions/runs/49573028979) и [Console checks](https://github.com/clipklop/poligon67/actions/runs/49573029052) — SUCCESS. Подтверждены 76 Python-тестов, 21 тест консоли и 10 проверок исторических серий, включая сверку frozen исходников через полную историю Git.

## Принятые результаты и проверки

[Отчёт Ollama](docs/experiments/OLLAMA_INKLING_LOCAL.md) и [исходные артефакты](examples/warehouse-ollama/README.md) сохраняют происхождение измерений. Локальная Ollama 0.40.21, `inkling-2-mini:26b-a5b-nvfp4`; runtime commit серии `15e8185`. Seeds 67, 68 и 69: LLM 3/3, scripted 3/3, по два действия и три проверки на запуск. Суммарно 6 вызовов / 16 432 provider-reported токена для LLM-серии; предварительная проба учитывается отдельно. Стоимость неизвестна.

Независимое ревью восстановило точные файлы HEAD `e4de835` через GitHub MCP и выполнило 56 runtime tests, 19 console tests и 2 artifact checks. Проверка сохранённых артефактов не является повторной генерацией на ПК. Визуальные снимки проверены; динамическая Chrome-приёмка документирована локальным исполнителем.

CI после исправления `ddc0876`: [Runtime checks](https://github.com/clipklop/poligon67/actions/runs/49538567349), [Console checks](https://github.com/clipklop/poligon67/actions/runs/49538566554), [Spec Kit setup](https://github.com/clipklop/poligon67/actions/runs/49538566671) — SUCCESS на проверенном HEAD. Runtime checks теперь вызывают существующий валидатор артефактов; изменения Ollama events.jsonl запускают Console checks.

Во всех трёх LLM-журналах исходный план A пересмотрен на B после наблюдения занятого A. При seed 67 модель назвала подцель A failed без отправки place(A); это заявленный моделью статус, отдельно от результата действий. Три повтора одного сценария не доказывают качество модели или переносимость на Roblox.

## Завершённое поручение

P67-003 и P67-005 приняты владельцем. Материалы конкурса требуют авторских данных и разрешённого доступа к демо; заявка не отправлена. Опубликованная игра, переход между серверами и нагрузочные испытания в объём не входили.

### Принятые исправления по ревью #15

[T023–T025](docs/implementation/P67-003.md#исправления-после-ревью-15) приняты после повторного ревью. В core 0.1.1 и адаптере GSA67 0.2.1 исправлены ожидание выплаты и классификация deadline. Оба фильтра Console CI включают `examples/gsa67/**/events.jsonl`.

Для исправленной версии проверены управляемые сессии и регрессионные тесты. Studio и Ollama повторно не запускались. Серия mvp-02 и её 12/12 относятся к измеренному HEAD `60af178` с исходниками runtime `371425e`.
