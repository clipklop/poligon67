# P67-002 — задачи

Каждая галочка требует свидетельства проверки. Свидетельства локальной приёмки собраны в [отчёте #11](../../docs/experiments/OLLAMA_INKLING_LOCAL.md).

- [x] LLM-T001 — подготовить spec/plan и согласовать отсутствие breaking changes envelope v1.0.
- [x] LLM-T002 — реализовать конфигурацию окружения и bounded stdlib HTTP transport. LLM-FR-001,002,006,012; AC-001,007,009.
- [x] LLM-T003 — реализовать ModelCallBudget и метрики с неизвестным usage. LLM-FR-005,009; AC-005,006,008.
- [x] LLM-T004 — реализовать bounded prompt, strict Decision/schema validation и конечные retry. LLM-FR-003,004,007,008; AC-002,004,009.
- [x] LLM-T005 — подключить llm к CLI/runner без изменения evaluator и scripted поведения. LLM-FR-010,011,013; AC-003,008.
- [x] LLM-T006 — выполнить meaningful CI tests и записать фактический результат, ограничения и настройку. Все offline AC.
- [x] LLM-T007 — выполнить реальный provider run при наличии явной конфигурации. LLM-AC-LIVE / AC-011. PASS для локальной Ollama, см. LOC-T004 и LOC-T005.

При недоступном executor локальная проверка помечается NOT RUN; GitHub Actions используется как отдельное реальное свидетельство исполнения тестов.

Evidence T002–T006: code 9cbb0d56b6bb679d0dc70eefa9ebf058eb8c900e, [Actions 49526927013](https://github.com/clipklop/poligon67/actions/runs/49526927013). Python 3.11 и 3.12: по 53 tests OK; отдельный scripted CLI baseline: success, 2/2 actions. Настоящий model run этим не подтверждается.

## P67-002A · [#11](https://github.com/clipklop/poligon67/issues/11)

- [x] LOC-T001 — интегрировать открытые #8, #9, #10 в отдельной ветке. Коммит `ae7fc5a`.
- [x] LOC-T002 — проверить loopback и локальные веса (LLM-FR-016). Ollama 0.40.21, `inkling-2-mini:26b-a5b-nvfp4`, digest `d183b1321cb5…`, remote-поля отсутствуют.
- [x] LOC-T003 — проверить выбор единственного поля лимита и отказ до запроса. LLM-FR-015 → LLM-AC-010.
- [x] LOC-T004 — проверить настоящий Decision с json_schema отдельно от запусков. LLM-FR-004,008,016 → LLM-AC-LOCAL.
- [x] LOC-T005 — собрать все исходы, JSONL, отчёты и снимки серии. LLM-FR-009,011,016 → LLM-AC-LIVE, LLM-AC-LOCAL, AC-011.
- [x] LOC-T006 — проверить actual/llm в браузере, сохранить снимки экрана. VC-T007 → VC-AC-009, AC-013. Chrome 158, [пять снимков](../../docs/experiments/OLLAMA_INKLING_LOCAL.md#снимки-экрана).
- [x] LOC-T007 — опубликовать манифест, отчёт с ограничениями и зависимый [черновик PR #12](https://github.com/clipklop/poligon67/pull/12). LLM-AC-LOCAL.
