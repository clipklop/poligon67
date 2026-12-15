# P67-002 — задачи

Каждая галочка требует свидетельства проверки. В этой ветке нет утверждения о работающем внешнем провайдере до LLM-AC-LIVE.

- [x] LLM-T001 — подготовить spec/plan и согласовать отсутствие breaking changes envelope v1.0.
- [ ] LLM-T002 — реализовать конфигурацию окружения и bounded stdlib HTTP transport. LLM-FR-001,002,006,012; AC-001,007,009.
- [ ] LLM-T003 — реализовать ModelCallBudget и метрики с неизвестным usage. LLM-FR-005,009; AC-005,006,008.
- [ ] LLM-T004 — реализовать bounded prompt, strict Decision/schema validation и конечные retry. LLM-FR-003,004,007,008; AC-002,004,009.
- [ ] LLM-T005 — подключить llm к CLI/runner без изменения evaluator и scripted поведения. LLM-FR-010,011,013; AC-003,008.
- [ ] LLM-T006 — выполнить meaningful CI tests и записать фактический результат, ограничения и настройку. Все offline AC.
- [ ] LLM-T007 — выполнить реальный provider run при наличии явной конфигурации. LLM-AC-LIVE / AC-011. Пока NOT RUN: ключ, модель и endpoint не настроены.

При недоступном executor локальная проверка помечается NOT RUN; GitHub Actions используется как отдельное реальное свидетельство исполнения тестов.
