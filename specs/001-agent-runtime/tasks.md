# Задачи — 001

Галочка означает проверенный результат реализации, а не начало работы или существование текста. Результаты M0 отражены в `docs/implementation/P67-001.md`; локальная проверка M1 и состояние M3 описаны в [отчёте #11](../../docs/experiments/OLLAMA_INKLING_LOCAL.md). Корректировки критериев сначала вносятся в spec/contract, затем в код. Номер GitHub issue может отличаться от стабильного идентификатора P67.

## M0 — P67-001: первый полный запуск

- [x] T001 — создать минимальный Python 3.11+ пакет/CLI и доступный импорт; stdlib runtime, понятные ошибки конфигурации. FR-002,023.
- [x] T002 — реализовать типы/валидацию contracts и семантику allowed_actions/revision; не принимать NaN/Infinity, unknown fields или неверные аргументы. FR-003,005,007.
- [x] T003 — реализовать изолированный склад, pickup/place/wait, reset, snapshot и копии observation. FR-004,008,010.
- [x] T004 — реализовать idempotency до stale revision и однократное управляемое занятие A. Зависит от T003. FR-006,009.
- [x] T005 — отдельный warehouse evaluator: goal, legal fallback, conservation, protected cargo. Зависит от T003. FR-011,012.
- [x] T006 — warehouse_scripted controller, plan.created/revised и остановка при отсутствии допустимой цели. Зависит от T002–T004. FR-008,013,015.
- [x] T007 — generic runner с injected dependencies/clock, budget, terminal priority и исключениями. Зависит от T002,T005,T006. FR-001,010,012.
- [x] T008 — JSONL envelope/payload, causal refs, RunReport, реальный hash/versions/counters, защита output от перезаписи. Зависит от T007. FR-013…017.
- [x] T009 — meaningful unittest по AC-001…010, включая fake-neutral adapter для границы ядра; не ограничиваться snapshot-тестами текста. Зависит от T004…T008. FR-022.
- [x] T010 — выполнить quickstart, сохранить краткий validation report с командами/exit/status и ограничениями; открыть PR с evidence и связью FR/AC. Зависит от T009. [PR #6](https://github.com/clipklop/poligon67/pull/6), implementation commit `9782c81`; CI Python 3.11/3.12 PASS. Слияние отдельно.

**DoD P67-001:** AC-001…010 проверены, тесты проходят, один actual warehouse run воспроизводим; scripted, synthetic и неподключённые интеграции названы честно. PR не сливается собственным автором без независимой проверки.

## M1 — P67-002: реальный LLM controller

- [x] T011 — выбрать доступный provider/model, документировать конфигурацию/timeout/redaction, ограниченный action schema и budget. Зависит от M0. FR-018.
- [x] T012 — реализовать controller + provider transport, конечные retry, учёт фактических calls/usage, явная ошибка конфигурации до запуска при отсутствии настройки (AC-011). FR-016,018.
- [x] T013 — проверить malformed response/timeout/budget и выполнить отдельный actual LLM warehouse run. AC-011 пройден, три запуска Ollama и отдельные тесты отказов HTTP.

## M2 — P67-003: адаптер GSA67

- [x] T014 — read-only capability preflight установленного Studio MCP и тестовой сборки; зафиксировать tools/версии/доступ. Можно параллельно M1 после M0.
- [x] T015 — [локальный адаптер Studio](../../docs/implementation/P67-003.md). Реализовать внешний allowlisted wrapper наблюдений/обычных действий, тестовую сессию Player и отдельные проверки задания/награды. FR-004,020.
- [x] T016 — [подтверждено в Studio](../../examples/gsa67/bcc9ae2/tune06/). Провести действительный курьерский run, сохранить trace и доказательства; без Studio оставить NOT RUN и точный blocker. Для LLM run зависит также от M1. AC-012.

## M3 — P67-004: визуальная консоль

- [x] T017 — загрузка и валидация JSONL, text-safe inspector, provenance/implementation statuses; не использовать встроенные synthetic истории как фактический источник. Зависит от event contract M0. FR-015,019.
- [x] T018 — граф плана, causal trace, timeline, выбор события, replay/pause/step; ошибки импорта и отсутствующие данные видимы. FR-013,019.
- [x] T019 — проверить actual M0/M1 traces, мобильный layout, клавиатуру и отсутствие повторного исполнения среды при replay. AC-013 пройден в Chrome, см. LOC-T006.

## M4 — P67-005: переносимость и свидетельства

- [x] T020 — [склад 6/6, GSA67 6/6](../../docs/experiments/MVP_02.md). Заморозить core commit, версии сред/модели, сценарии и бюджеты; запустить две реальные среды. Зависит от M1,M2. FR-021.
- [x] T021 — [индекс mvp-02](../../examples/portability/mvp-02/manifest.json) охватывает все 12 слотов. Собрать все попытки и реальные метрики; разделить policy/environment/controller/tool ошибки, tuning и evaluation эпизоды. FR-014,016.
- [x] T022 — [демо обеих сред и материалы заявки](../../docs/experiments/AI_HORIZONS.md). Подготовить короткое демо с графом/trace и ограничениями, доступные материалы заявки; не считать написанный текст фактом подачи. Зависит от M3,T020,T021. AC-014.

## Продолжение после M4

Межэпизодная память, два координирующихся агента, очередь изолированных run и новые игровые движки оформляются отдельными спецификациями. Сравнение координации — 2 независимых против 2 координирующихся при одинаковом суммарном бюджете. Пропускная способность и переносимость — разные эксперименты.

## Ревью #15 · P67-003/005

- [x] T023 — AC-012, FR-011,020,022. Проверить отложенную, отсутствующую и чужую выплату, отсутствие новых мутаций и свежую оценку при stop.
- [x] T024 — AC-005, FR-010,012,022. Различить общий deadline, локальный timeout и неопределённый эффект команды на управляемых часах.
- [x] T025 — FR-019,021, AC-014. Включить диагностические трассы GSA67 в оба фильтра Console CI и проверить неизменность свидетельств mvp-02.
