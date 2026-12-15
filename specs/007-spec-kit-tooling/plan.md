# План P67-007

1. Закрепить specify-cli==1.5.0 отдельно от зависимостей runtime.
2. Выполнить официальный init с Codex skills и Bash scripts в feature-ветке.
3. Сравнить защищённые документы; при изменении восстановить их и завершить проверку с ошибкой.
4. Проверить наличие стандартных skills и вывести воспроизводимый манифест.
5. Сохранить официально сгенерированные файлы, проверить переносимость путей и документацию.
6. Обновить README и SDD-инструкции; проверить runtime и открыть PR.

Рабочий executor отключился после успешной установки CLI. Инициализация и проверки выполняются в GitHub Actions с contents:read; запись результата в ветку выполняется через уже авторизованный GitHub MCP. Workflow не получает доступ к ключам модели, не запускает Codex и не коммитит самостоятельно.

Источники: https://github.com/github/spec-kit/releases/tag/v1.5.0, https://github.github.com/spec-kit/installation.html, https://github.github.com/spec-kit/integrations/codex.html.
