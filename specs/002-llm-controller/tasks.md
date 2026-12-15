# P67-002 — задачи

Каждая галочка требует свидетельства проверки. В этой ветке нет утверждения о работающем внешнем провайдере до LLM-AC-LIVE.

- [x] LLM-T001 — подготовить spec/plan и согласовать отсутствие breaking changes envelope v1.0.
- [x] LLM-T002 — реализовать конфигурацию окружения и bounded stdlib HTTP transport. LLM-FR-001,002,006,012; AC-001,007,009.
- [x] LLM-T003 — реализовать ModelCallBudget и метрики с неизвестным usage. LLM-FR-005,009; AC-005,006,008.
- [x] LLM-T004 — реализовать bounded prompt, strict Decision/schema validation и конечные retry. LLM-FR-003,004,007,008; AC-002,004,009.
- [x] LLM-T005 — подключить llm к CLI/runner без изменения evaluator и scripted поведения. LLM-FR-010,011,013; AC-003,008.
- [x] LLM-T006 — выполнить meaningful CI tests и записать фактический результат, ограничения и настройку. Все offline AC.
- [ ] LLM-T007 — выполнить реальный provider run при наличии явной конфигурации. LLM-AC-LIVE / AC-011. Пока NOT RUN: ключ, модель и endpoint не настроены.

При недоступном executor локальная проверка помечается NOT RUN; GitHub Actions используется как отдельное реальное свидетельство исполнения тестов.

Evidence T002–T006: code b51ab948d2fd7adad3486558bff56d6f3f6611f8, [Actions 49526210804](https://github.com/clipklop/poligon67/actions/runs/49526210804). Python 3.11 и 3.12: по 52 tests OK; отдельный scripted CLI baseline: success, 2/2 actions. Настоящий model run этим не подтверждается.
