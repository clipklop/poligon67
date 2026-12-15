# Передача разработки агенту

## Итог на локальной сборке bcc9ae2

[Курьерский сценарий](implementation/P67-003.md) и [испытание двух сред](experiments/MVP_02.md) приняты владельцем после независимого ревью. Цепочка PR #13 → #14 → #15 включена в main, merge commit `2c64e3d9fa61133e1a21009deb340956f47c2856`. [Поручение](codex/MVP_FINAL_ACCEPTANCE.md) завершено и сохраняется как основание выполненного объёма.

Live-серия mvp-02 относится к measured HEAD `60af178` и runtime source `371425e`. Принятые исправления core 0.1.1 / GSA67 adapter 0.2.1 проверены регрессионными тестами; новых запусков Studio и Ollama для них не было.

## Что уже готово

- P67-001: общий runner, склад, scripted baseline, evaluator и event contract.
- P67-007: официальный Spec Kit 1.5.0 и Codex skills.
- P67-002 / P67-002A: LLM controller, явное token-limit field, настоящая локальная Ollama-серия и сохранённые результаты.
- P67-004: консоль, читающая actual/LLM trace; браузерная приёмка опубликована.

[Ревью принятого этапа](https://github.com/clipklop/poligon67/pull/12#pullrequestreview-6350805242), [отчёт](experiments/OLLAMA_INKLING_LOCAL.md), [артефакты](../examples/warehouse-ollama/README.md). Пять снимков и результаты модели не заменяют новую проверку Roblox.

## Проверка завершённой работы

| Задачи | Свидетельство |
|---|---|
| T014–T016 / AC-012 | [Стенд, ввод, квитанция и шесть проб](implementation/P67-003.md) |
| T020–T021 / AC-014 | [Двенадцать измерений](../examples/portability/mvp-02/manifest.json) после фиксации кода |
| T022 | [Демо](../examples/portability/mvp-02/demo/episodes.mp4) и [заявка](experiments/AI_HORIZONS.md) |

Для проверки сохранённых свидетельств выполнить `python examples/portability/mvp-02/verify.py -v` из полной копии Git с test extra. Команда не запускает Studio или модель. Для последующих испытаний создавать отдельный протокол с актуальными версиями. Подача заявки остаётся за владельцем.

## Границы доступа

Сначала читать актуальные `AGENTS.md`, применимую спецификацию и необходимые исходники `city-chaos`. Игровой репозиторий в этом поручении не меняется. Git/Rojo остаются источником управляемых скриптов. Не публиковать place и не создавать рабочие DataStore-записи.

Модель не получает произвольный execute tool, привилегированный snapshot, телепортацию или административную выдачу награды. Успех определяется отдельным evaluator по действительному состоянию тестовой среды.

## Передача исполнения

Результаты mvp-02 и исходные файлы находятся в [examples/portability/mvp-02](../examples/portability/mvp-02/README.md). [Пакет заявки](experiments/AI_HORIZONS.md) подготовлен без внешней публикации.

Ранее завершённое задание [OLLAMA_LOCAL_ACCEPTANCE.md](codex/OLLAMA_LOCAL_ACCEPTANCE.md) сохранено как история. Его инструкции про открытые PR #8–#10 больше не действуют как текущее продолжение.
