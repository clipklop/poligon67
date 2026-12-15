# mvp-02 · склад и GSA67

[Отчёт](../../../docs/experiments/MVP_02.md) · [видео](demo/episodes.mp4) · [идентификаторы событий и кадры](demo/browser.json)

Протокол [freeze.json](freeze.json) сохранён до первой измеряемой попытки. В [manifest.json](manifest.json) по одной записи на каждый из 12 запусков. Диагностические попытки на разных версиях вынесены в [отдельный индекс](../../gsa67/bcc9ae2/tuning.json). Весь набор хранится в частном репозитории. Сама игра не копируется в Git.

Для разбора откройте console/index.html и выберите [склад](warehouse-llm-69/events.jsonl) или [город](gsa67-llm-67/events.jsonl). Отдельно доступны [снимок оценщика](gsa67-llm-67/state.json), [отчёт](gsa67-llm-67/report.json) и [аудит Studio](gsa67-llm-67/studio.json). В аудите расстояния before и after даны в десятых долях единицы мира. Идентификаторы игрока заменены на local при получении данных. Значение stopped подтверждает возврат из Play в Edit.

Проверка из корня проекта с test extra и полной историей Git выполняется командой `python examples/portability/mvp-02/verify.py -v`. Она не вызывает LLM или Studio. Без исторического объекта Git проверка исходного коммита будет явно пропущена.
