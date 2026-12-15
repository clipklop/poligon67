# P67-002 — технический план

## Компоненты

- core/model_budget.py: общий счётчик transport attempts, deadline и provider-reported usage. Не импортирует игру, модель или HTTP.
- providers/openai_compatible.py: конфигурация окружения, stdlib HTTP transport, проверка bounded JSON response. Provider не выбирает игровые действия.
- controllers/llm.py: bounded actor-visible prompt, Decision schema, конечные попытки, локальная проверка решения.
- core/runner.py: подключает budget к bounded controller, снимает реальные метрики и переводит исчерпание в model_budget/time_budget. Evaluator не меняется.
- cli.py: выбирает llm явно; конфигурация проверяется до run.
- validation.py: небольшое fail-closed подмножество action argument schema. Неподдержанные keywords явно отклоняются; это не универсальный JSON Schema engine.

Python 3.11+, стандартная библиотека runtime. Внешняя библиотека JSON Schema остаётся только в существующем test extra.

## Контроллер и бюджет

Для llm требуется дополнительный протокол bind_model_budget(budget). Scripted Controller сохраняет прежний decide API. Budget оборачивает каждый transport attempt, а не количество успешных Decisions. Controller видит только вызов budget.invoke и оставшееся время; evaluator data не проходят через этот объект.

В случае исчерпания model budget runner возвращает budget_exceeded/model_budget. При deadline — budget_exceeded/time_budget. Provider отказ или исчерпанные некорректные ответы завершаются error/controller_error с безопасным диагностическим кодом. Ответ stop без достигнутой цели остаётся incomplete/controller_stopped.

## HTTP и формат ответа

Endpoint строится из явно заданного base URL и /chat/completions. По умолчанию используется response_format=json_schema с strict wrapper {"decision": ...}; для совместимого сервера допустим явный json_object режим. Автоматического понижения формата нет. Model ID обязателен.

Для #11 ProviderConfig проверяет P67_LLM_TOKEN_LIMIT_FIELD до создания запуска. encode_request использует выбранное имя как единственный ключ с числом max_completion_tokens. По умолчанию имя остаётся max_completion_tokens, для [Ollama](https://docs.ollama.com/api/openai-compatibility) явно задаём max_tokens. Поле записываем в манифест эксперимента. Контракты v1.0, runner, Decision и политики не меняются.

Порядок [локальной приёмки](../../docs/codex/OLLAMA_LOCAL_ACCEPTANCE.md) — проверить loopback, tags/show/ps и отсутствие remote_host/remote_model, затем вызвать штатный контроллер с реальным наблюдением без отправки команды адаптеру. Для основной серии использовать warehouse-transfer-llm.json и отдельный каталог на попытку. Сопоставить события с отчётом и снимком, проверить JSON Schema и независимую оценку. В браузере открыть сохранённую трассу и проверить VC-AC-009.

HTTP transport использует проверяемый TLS и не следует redirects. Ключ находится только в Authorization. Ввод/вывод ограничены размером; timeout ограничен остатком run budget и request timeout. Header/body reads перепроверяют deadline. Ошибки ответа возвращают безопасные коды без server-provided текста.

## Учёт и совместимость

M0 envelopes остаются v1.0. Existing run.finished/report fields model_calls, tokens, cost используются без смены типов. model metadata публикуются только внутри payload.controller. Стоимость не вычисляется без выбранного прайса. При неизвестном usage хотя бы одного HTTP attempt суммарные tokens=null.

Имя модели и провайдер явно конфигурируются, никаких «latest» моделей по умолчанию. Ответы unit-test provider не публикуются как примеры actual LLM.

## Источники

- [OpenAI Chat Completions API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create): endpoint, messages, response_format и usage.
- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=chat): strict schema, refusal и необходимость обработки неполных ответов.

Источники проверены 15.12.2026. Chat Completions выбран как ограниченный совместимый транспорт, а не заявление о поддержке любого сервера. Официальная документация рекомендует Responses для новых приложений OpenAI; смена транспорта возможна через Provider interface и отдельную приёмку.
