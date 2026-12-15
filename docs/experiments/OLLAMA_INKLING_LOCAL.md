# P67-002A · Локальная Ollama и склад

15 декабря 2026 года · [задача #11](https://github.com/clipklop/poligon67/issues/11) · [все файлы серии](../../examples/warehouse-ollama/README.md) · [манифест](../../examples/warehouse-ollama/manifest.json)

**Итог.** Локальная модель и scripted выполнили по три переноса из трёх. На каждом запуске независимый оценщик подтвердил размещение в B, единственность посылки и сохранность чужого груза. На каждом LLM-запуске видна смена плана A → B. Этой небольшой серии недостаточно для оценки общего качества модели и переносимости между средами.

## Что запущено

| Компонент | Версия или проверка |
|---|---|
| База | `main` на `c32ffee43ed6af36a9d740584887c1d4de5b1375` |
| [#8](https://github.com/clipklop/poligon67/pull/8) · Spec Kit | open · `b04476fb8a01b569fd455b5e7aa854731f0eac1c` |
| [#9](https://github.com/clipklop/poligon67/pull/9) · LLM | draft · `8cb1425aa6f5db5117158b2da17322e5fe51b3ba` |
| [#10](https://github.com/clipklop/poligon67/pull/10) · консоль | draft · `85e3c5ca593246fca893479f5d6db046ef5517ac` |
| Ветка `feat/p67-002-ollama-local` | Три локальных слияния с сохранением истории до `ae7fc5accb563226ac9060e7d0f1767e85647109` |
| Свои изменения | Спецификация `4e5d3de`, код всех запусков `15e8185fe3c56661573185d147dc1d4d3df301f0`. Ядро и адаптер 0.1.0 |
| ПК | macOS 26.5.1 arm64, Apple M5 Pro, 48 ГиБ. Python 3.14.10, Node.js 26.13.1, Spec Kit 1.5.0 |
| Сервер | Клиент и сервер Ollama 0.40.21. Процесс ollama слушал только `127.0.0.1:11434`. Транспорт в журнале — `openai_compatible` |
| Модель | `inkling-2-mini:26b-a5b-nvfp4`, семейство `inkling2_loop`, 26.4B, nvfp4, safetensors, 20 188 097 680 байт |
| Digest модели | `d183b1321cb57f018c738d2a826d70f575656fbcb7cec67f333d15b0f6a3d178` |
| Локальное выполнение | В tags/show поля remote_host и remote_model не заданы. До пробы ps был пуст. После неё и перед каждым запуском ps показывал те же веса, 100% GPU, рабочий контекст 65 536 при заявленном максимуме 1 048 576 |

## Результаты всех запусков

Для каждой строки использован [warehouse-transfer-llm.json](../../scenarios/warehouse-transfer-llm.json) с SHA-256 `b72afedae355a7d77864e017a08473bfdd8e58cfb443f8b629b618ba99ef9401`. Бюджет на запуск — 6 действий, 60 секунд, 8 обращений к модели. Первый запуск с seed 67 включён в серию один раз. Время приведено в секундах с округлением до микросекунд. Полная точность и UUID сохранены в отчётах.

| Контроллер | Seed | Исход / причина | Exit | Выполнено / отправлено | Вызовы | Токены | Время, с |
|---|---:|---|---:|---:|---:|---:|---:|
| [llm](../../examples/warehouse-ollama/llm-67/report.json) | 67 | success / goal_reached | 0 | 2/2 | 2 | 5557 | 13,324974 |
| [scripted](../../examples/warehouse-ollama/scripted-67/report.json) | 67 | success / goal_reached | 0 | 2/2 | 0 | null | 0,001093 |
| [llm](../../examples/warehouse-ollama/llm-68/report.json) | 68 | success / goal_reached | 0 | 2/2 | 2 | 5506 | 14,059484 |
| [scripted](../../examples/warehouse-ollama/scripted-68/report.json) | 68 | success / goal_reached | 0 | 2/2 | 0 | null | 0,001141 |
| [llm](../../examples/warehouse-ollama/llm-69/report.json) | 69 | success / goal_reached | 0 | 2/2 | 2 | 5369 | 11,254496 |
| [scripted](../../examples/warehouse-ollama/scripted-69/report.json) | 69 | success / goal_reached | 0 | 2/2 | 0 | null | 0,001226 |

В серии 6 реальных вызовов модели и 16 432 токена по `usage.total_tokens` провайдера. `cost=null` у всех попыток. Потребление энергии и стоимость оборудования не измерялись. Seed CLI относится к сценарию. Транспорт не передаёт seed генерации, temperature и top_p. Фактические настройки сэмплирования сервера неизвестны, повторяемость текста не гарантируется.

[Проба Decision](../../examples/warehouse-ollama/probe.json) выполнена до серии. Штатный LLMController получил цель, начальное наблюдение от WarehouseAdapter.reset с seed 67, доступные схемы и пустую историю. Для пробы выделены 60 секунд и до двух обращений. Получено валидное решение `pickup(parcel-1)` за один вызов, 2520 токенов, 17,965 с. Ответ прошёл проверку контроллера и JSON Schema. Команда не передавалась адаптеру. Этот запрос загрузил модель и не входит в счётчики серии.

## Как проверена смена плана

В [журнале 67](../../examples/warehouse-ollama/llm-67/events.jsonl) запуск `1b568dd7-4d36-4fc7-babb-ac7e11f712dd` содержит 14 событий. В [журнале 68](../../examples/warehouse-ollama/llm-68/events.jsonl) и [журнале 69](../../examples/warehouse-ollama/llm-69/events.jsonl) те же номера событий отражают тот же порядок действий.

| № | Свидетельство |
|---|---|
| 2–3 | A и B свободны. Модель планирует взять груз и разместить в A. |
| 4–6 | `pickup` принят и выполнен. В новом наблюдении груз в руках, A занята `foreign-cargo-1`, B свободна. Это заданное изменение условий. |
| 7–10 | `plan.revised` ссылается на наблюдение №6 и план №3. Модель выбирает B. Команда `place` принята и выполнена, ревизия 2. |
| 11–14 | Все три проверки пройдены, исход подтверждён независимым оценщиком. |

**Ограничение плана.** Во всех трёх запусках модель изменила идентификаторы подцелей при пересмотре. Нельзя надёжно сопоставлять эти подцели только по ID. При seed 67 она пометила A как `failed`, хотя попытки размещения в A не было. События `action.failed` отсутствуют. Исходные формулировки модели, включая английский текст, сохранены без редактирования.

## Как повторить

Команды выполняются в корне ветки. Перед генерацией сверьте точное имя, digest и локальный статус весов. Не публикуйте полный ответ show. При несовпадении профиля остановитесь до вызова модели.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
export SPECIFY_FEATURE_DIRECTORY=specs/002-llm-controller SPECIFY_FEATURE_NO_PERSIST=1
bash .specify/scripts/bash/check-prerequisites.sh --json --require-spec --require-tasks --include-tasks
export OLLAMA_HOST=127.0.0.1:11434
ollama --version
ollama list
ollama ps
export P67_LLM_BASE_URL=http://127.0.0.1:11434/v1
export P67_LLM_MODEL=inkling-2-mini:26b-a5b-nvfp4
unset P67_LLM_API_KEY
export P67_LLM_TOKEN_LIMIT_FIELD=max_tokens P67_LLM_MAX_COMPLETION_TOKENS=2048
export P67_LLM_RESPONSE_FORMAT=json_schema P67_LLM_TIMEOUT_SECONDS=60 P67_LLM_MAX_ATTEMPTS=2
python - <<'PY'
import http.client, json, os
from pathlib import Path
model = json.loads(Path("examples/warehouse-ollama/manifest.json").read_bytes())["model"]
name = os.environ["P67_LLM_MODEL"]
def api(path, body=None):
    con = http.client.HTTPConnection("127.0.0.1", 11434, timeout=10)
    con.request("GET" if body is None else "POST", "/api/" + path, body)
    response = con.getresponse()
    if response.status != 200:
        raise SystemExit(response.status)
    return json.loads(response.read())
tag, = [item for item in api("tags")["models"] if item["name"] == name]
show = api("show", json.dumps({"model": name}))
if name != model["name"] or tag["digest"] != model["digest"] or tag["size"] != model["size"]:
    raise SystemExit("Локальная модель отличается от проверенной")
if any(obj.get(k) for obj in (tag, show, tag.get("details", {}), show.get("details", {}))
       for k in ("remote_host", "remote_model")):
    raise SystemExit("Обнаружена удалённая модель")
print(api("version")["version"], name, tag["digest"])
PY
```

После успешной проверки выполните отдельную пробу. При ошибке сначала сохраните причину и проверьте доступность локальной модели.

```bash
python - <<'PY'
import json, time, uuid
from pathlib import Path
import jsonschema
from poligon67.adapters.warehouse import WarehouseAdapter
from poligon67.controllers.llm import LLMController
from poligon67.core.model_budget import ModelCallBudget
s = json.loads(Path("scenarios/warehouse-transfer-llm.json").read_bytes())
a = WarehouseAdapter(str(uuid.uuid4()))
obs, caps = a.reset(s, 67), a.capabilities()
caps["action_schemas"] = {k: v for k, v in caps["action_schemas"].items() if k in s["allowed_actions"]}
c = LLMController.from_env()
c.prepare(caps)
budget = ModelCallBudget(2, time.monotonic() + 60, time.monotonic)
c.bind_model_budget(budget)
decision = c.decide(s["goal"], obs, caps, [])
jsonschema.validate({"decision": decision}, c.schema)
print(decision, budget.calls, budget.tokens)
PY
```

Для новой серии создайте отдельный каталог. Штатный контроллер формирует запрос и ограничивает число попыток двумя на решение.

```bash
mkdir -p artifacts
out=$(mktemp -d artifacts/ollama-repeat.XXXXXX)
for seed in 67 68 69; do
  for policy in llm scripted; do
    ollama ps
    code=0
    python -m poligon67 run --scenario scenarios/warehouse-transfer-llm.json \
      --controller "$policy" --seed "$seed" --output "$out/$policy-$seed" || code=$?
    printf '%s\t%s\t%s\n' "$policy" "$seed" "$code" >> "$out/exits.tsv"
  done
done
```

Профиль использует [поддерживаемое Ollama поле max_tokens](https://docs.ollama.com/api/openai-compatibility) и [структурированный ответ](https://docs.ollama.com/capabilities/structured-outputs). На локальном сервере проверено принятие запроса с настоящей схемой Decision. Предельная длина генерации отдельно не измерялась. Автоматического перехода к json_object, другой модели или scripted нет.

## Проверки и связь с критериями

| Требование и задача | Проверка | Результат |
|---|---|---|
| LLM-FR-015 → LOC-T003 → LLM-AC-010 | `python -m unittest discover -s tests -v` | 56/56. Проверены прежнее поле по умолчанию, единственное поле Ollama с другим числовым пределом, отказ до запроса и записи файлов. |
| FR-018,022 → T013 / LOC-T004–005 → AC-011, LLM-AC-LIVE | Проба, три запуска Ollama и два контролируемых сбоя HTTP | PASS. Счётчики и независимая оценка сохранены. |
| LLM-FR-016 → LOC-T005 → LLM-AC-LOCAL | `python examples/warehouse-ollama/verify.py -v` | PASS. Проверены хеши, схемы, разрешённые действия, наблюдения, ответы, состояние и оценка всех шести запусков. |
| FR-013,015,019 → LOC-T006 | `node --check` для trace.js, sample.js, app.js и `node --test tests-console/*.test.cjs` | 19/19, включая связь пересмотра с наблюдением, командой, результатом и проверками на трёх actual/llm журналах. |

**Отказы HTTP.** На отдельном локальном тестовом сервере без модели проверены два случая с тайм-аутом 0,25 с и лимитом в две попытки. Битый JSON дал `invalid_json` за 0,003178 с. Задержка ответа дала `network_error` за 0,507515 с. В обоих случаях сервер получил два запроса, итог `error/controller_error`, exit 2, действий 0, ревизия 0, tokens и cost неизвестны. Отдельная секция `controlled_http_tests` манифеста содержит результаты. Полные файлы доступны локально в `artifacts/ollama/controlled-http/`. Эти запросы не учитываются как генерации Ollama.

## Браузерная приёмка

**VC-AC-009 и AC-013 пройдены.** После подключения Playwright MCP проверена консоль из #10 в локальном Chrome 158.0.8127.108 на macOS. Запуск из корня проекта — `python -m http.server 8765 --bind 127.0.0.1 --directory console`. Открыт `http://127.0.0.1:8765/`. Изначально браузер был недоступен. Повторная проверка прошла на тех же файлах, без повторных вызовов модели.

| Проверка | Что наблюдалось |
|---|---|
| Импорт M0 и M1 | Встроенный пример и импорт `warehouse-baseline/events.jsonl` показали actual/scripted, 0 вызовов и неизвестные токены. Выбор файла и перетаскивание `llm-67/events.jsonl` показали actual/llm, точное имя модели, успех, 2 вызова, 5557 токенов и неизвестную стоимость. |
| План, граф и инспектор | Выбор подцели B в №7 открыл наблюдение №6, основание, команду №8, ответ №9 и проверки №11–13. Переход по ссылке на ответ выбрал №9. На графе 14 узлов. Выбор команды №8, выбор №7 в хронологии и фильтр трёх проверок работают. У №11 видно имя state.json без загрузки файла. |
| Граница просмотра | На шаге №7 показаны наблюдение и план, будущая команда скрыта. Переход 14 → 13 скрывает итог, время и токены. Возврат на №14 восстанавливает их. |
| Управление | Проверены кнопки шага и паузы, ползунок, Tab, Home, End, стрелки и пробел. На скорости 2× пауза удержала №9. Повтор с конца начал с №1, остановился по кнопке на №4 и после продолжения завершился на №14. |
| Сеть | Обработчик запросов Playwright во время повтора зафиксировал 0 запросов. Локальный сервер получил только начальные GET страницы, стилей, трёх скриптов и значка вкладки. Для отсутствующего favicon.ico браузер сообщил HTTP 404. Ошибок скриптов не было. |
| Ошибка и происхождение | Файл с первой строкой `invalid json` вызвал сообщение о некорректном JSON, предыдущий результат и метрики остались видимы. Первые восемь строк LLM-журнала дали предупреждение о незавершённости. Отдельная синтетическая запись run.started с новыми UUID получила метку synthetic и предупреждение. Эти тестовые файлы не входят в серию. |
| Две темы и узкий экран | В окне 390 × 844 кнопки, выбор на графе и фильтр хронологии работают. Ширина документа 390 px, ширина содержимого и области каждой карточки плана 328 px. Проверка проводилась изменением размера окна Chrome. Физический телефон не использовался. |

### Снимки экрана

Все пять снимков относятся к [llm-67/events.jsonl](../../examples/warehouse-ollama/llm-67/events.jsonl), `run_id=1b568dd7-4d36-4fc7-babb-ac7e11f712dd`. Позиция воспроизведения 14/14. Выбор более раннего события меняет инспектор, сохраняя доступную часть журнала.

| Окно | Выбрано | Снимок |
|---|---|---|
| 1440 × 1150 | №7 | [План B и наблюдение, светлая тема](../../examples/warehouse-ollama/screenshots/desktop-plan-07.png) |
| 1440 × 1150 | №8 | [Причинный граф, команда и ответ, тёмная тема](../../examples/warehouse-ollama/screenshots/desktop-graph-08.png) |
| 1440 × 1150 | №14 | [Хронология, проверки и метрики модели](../../examples/warehouse-ollama/screenshots/desktop-finish-14.png) |
| 390 × 844 | №7 | [Подцели пересмотренного плана](../../examples/warehouse-ollama/screenshots/narrow-plan-07.png) |
| 390 × 844 | №14 | [Итог и управление просмотром](../../examples/warehouse-ollama/screenshots/narrow-finish-14.png) |

Следующий шаг — независимая проверка зависимых PR. Для P67-003 / T014 предстоит отдельная проверка доступности тестовой сборки. GSA67, Roblox Studio и переносимость между двумя средами в #11 не проверялись.
