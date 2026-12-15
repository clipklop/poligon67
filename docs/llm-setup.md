# Подключение LLM-controller (P67-002)

## Статус

Код подключает реальный HTTP transport к явно заданному OpenAI-compatible Chat Completions endpoint. Он не использует scripted policy или записанную трассу в качестве ответа модели.

**Настоящий provider run: NOT RUN.** В рабочем окружении не были настроены endpoint, model и key. Проверки с mock transport подтверждают поведение кода и независимого оценщика, но не качество решений, доступность модели или совместимость конкретного сервера. AC-011 остаётся открытым. Результаты CI и известные пределы: [P67-002](implementation/P67-002.md).

## Конфигурация

CLI читает переменные окружения, но не загружает .env автоматически. [.env.example](../.env.example) — образец названий, без ключей и без выбранной за пользователя модели.

| Переменная | Значение |
|---|---|
| P67_LLM_BASE_URL | Обязательный base URL, например https://api.openai.com/v1; transport добавит /chat/completions |
| P67_LLM_MODEL | Обязательный идентификатор доступной вам модели; значения по умолчанию нет |
| P67_LLM_API_KEY | Обязателен для удалённого endpoint; для явно указанного loopback может отсутствовать |
| P67_LLM_RESPONSE_FORMAT | json_schema по умолчанию; json_object — только явный выбор |
| P67_LLM_TIMEOUT_SECONDS | 20 по умолчанию, больше 0 и не больше 60; дополнительно ограничен остатком run deadline |
| P67_LLM_MAX_ATTEMPTS | 2 по умолчанию; 1..3, включая первую попытку на одно решение |
| P67_LLM_MAX_COMPLETION_TOKENS | Числовой предел генерации от 64 до 8192, по умолчанию 2048 |
| P67_LLM_TOKEN_LIMIT_FIELD | Единственное поле лимита в HTTP-запросе. По умолчанию `max_completion_tokens`. Для [Ollama](https://docs.ollama.com/api/openai-compatibility) явно выберите `max_tokens`. Любое другое значение отклоняется до запуска. |

Удалённый URL требует HTTPS. HTTP допустим только для явно настроенного localhost или loopback IP. Userinfo, query и fragment в URL запрещены. Redirects не выполняются; endpoint и ключ не попадают в trace metadata. OPENAI_API_KEY автоматически не подхватывается: выбор конфигурации должен быть явным.

Пример для bash после установки проекта. Сначала подставьте выбранную доступную модель. Ключ вводится без отображения и без включения в команду history:

~~~bash
python -m pip install -e .
export P67_LLM_BASE_URL='https://api.openai.com/v1'
export P67_LLM_MODEL='MODEL_YOU_SELECTED'
read -rs -p 'API key: ' P67_LLM_API_KEY
printf '\n'
export P67_LLM_API_KEY
export P67_LLM_RESPONSE_FORMAT='json_schema'
python -m poligon67 run \
  --scenario scenarios/warehouse-transfer-llm.json \
  --controller llm \
  --output artifacts/llm-run-001 \
  --seed 67
~~~

Эта команда отправляет реальные запросы настроенному серверу. Возможность и цена вызовов определяются выбранным provider/account; проект не выбирает платный тариф, не ищет ключи в других проектах и не делает запросов при отсутствии конфигурации.

Каталог output должен быть новым или пустым. Пустая/неверная конфигурация завершается ошибкой до создания actual events. Ошибка сервера во время запуска оставляет фактический конечный исход, счётчики попыток и независимые проверки в report.json. CLI возвращает 0 для success, 1 для budget_exceeded/incomplete/invariant_violation, 2 для ошибки.

## Бюджеты и честное сравнение

Новый warehouse-transfer-llm.json сохраняет цель, начальное состояние, perturbation и evaluator исходного warehouse-transfer.json, но имеет явные бюджеты: 6 действий, 60 секунд, 8 model calls. M0 baseline не изменён и по-прежнему имеет max_model_calls=0. Подключение LLM к сценарию с нулевым лимитом модели завершится model_budget без HTTP-вызова.

Каждая транспортная попытка расходует общий max_model_calls, включая network errors, HTTP 429/5xx и повтор после неверного Decision. Повторы не обходят max_seconds. Ошибки 400/401/403, отказ модели и незавершённый ответ не запускают автоматический перебор моделей/endpoint/форматов.

Для сравнения scripted и llm запускайте обе политики на одном и том же файле сценария, с одинаковыми бюджетами и seed, в разных output directories. Сохраняйте scenario_sha256 и все исходы, включая ошибки. Сравнение двух различных budget profiles не доказывает превосходство политики.

## Контракт сервера и адаптеров

Transport использует POST /chat/completions, messages, model, stream=false, response_format и выбранное поле лимита токенов. Адрес сервера не меняет выбор поля. Transport ожидает ровно один элемент choices, message.content или refusal, finish_reason и необязательный usage.total_tokens. Совместимость конкретного сервера проверяется отдельно.

В режиме json_schema отправляется strict JSON schema с корневым объектом decision. Если сервер или модель не поддерживает этот режим, ошибка сохраняется как ошибка. Для сервера с JSON mode можно явно выбрать json_object; локальная проверка Decision и аргументов при этом сохраняется. Автоматического downgrade нет.

LLM-controller получает только goal, actor observation, опубликованные capabilities и последние 6 собственных шагов. Он не получает исходный setup, расписание управляемых perturbations или evaluator snapshot/checks. Prompt просит короткое публичное объяснение выбора и список задач; внутренние рассуждения модели не запрашиваются.

Поддержанное подмножество action argument schemas:

- Закрытые object: properties, все свойства в required, additionalProperties=false.
- array с items; string, integer, number, boolean, null.
- enum, minLength/maxLength, minItems/maxItems, minimum/maximum, description.
- До 8 уровней вложенности, 128 schema nodes и 32 полей в одном object. Неизвестные keywords отклоняются при preflight.

Ответ проверяется как JSON без повторяющихся ключей, бесконечных чисел и NaN, затем как Decision и как разрешённое действие с допустимыми аргументами. Невалидный ответ не передаётся адаптеру. Сам адаптер проверяет семантику и expected_revision; успех определяет отдельный evaluator.

## Трассы и ограничения

Event/report schema остаётся 1.0; новых типов событий нет. В run.started.payload.controller присутствуют provider, настроенная model и response_format. Это конфигурация запроса, а не утверждение о точном внутреннем deployment модели за alias.

model_calls — число начатых попыток transport. tokens суммирует только provider-reported total_tokens, когда usage известен для каждой попытки; при неизвестной части или отсутствии вызовов поле равно null. cost всегда null: источник актуального pricing не подключён. Raw HTTP error bodies и произвольные exception messages не сохраняются; используются безопасные коды. Записи mock tests не публикуются как демонстрационные actual LLM artifacts.

Request ограничен 128 KiB, response body — 256 KiB; дополнительно ограничено чтение status/headers/body. Socket timeout уменьшается с остатком времени, в том числе внутри чтения заголовков и между chunks. Поздний ответ никогда не превращается в игровое действие. Синхронный stdlib transport не гарантирует жёсткое прерывание зависшего системного DNS resolver или произвольного адаптера. Такие вызовы проверяются по deadline после возврата; это не realtime sandbox.

## Основание API

Первичные источники, проверенные при подготовке:

- [OpenAI Chat Completions create](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).
- [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=chat).

OpenAI рекомендует Responses API для новых OpenAI applications. Здесь Chat Completions выбран как ограниченный compatibility transport для нескольких явно подключаемых серверов. Это не гарантия совместимости всех моделей или providers.

## Закрытие live gate AC-011

После явной настройки выполните один реальный запуск и проверьте его report/events/state, schema validation, model_calls, provider-reported usage и независимый evaluator. Сохраните честный outcome, включая отказ или ошибку. Для заявления об адаптации требуется наблюдаемый выбор после изменения среды; для качества и сравнения — отдельная серия повторов. Пока такого прогона нет, issue #2 и AC-011 не закрываются.
