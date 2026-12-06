# GM API основной сборки Goob

Клиентский GM API и stdio MCP входят в исходники основной `GoobStation-Events`. Сервер и клиент сохраняют ревизию `e55c74b7`; GM-клиент собирается из неё с отдельным выходным каталогом `bin/GmClient`. Это режим той же версии, не вторая постоянная сборка. Клиент действует через обычную игровую авторизацию и права. Серверный LocalAutomation для работы GM API не требуется.

## Подготовка

Из корня этой папки в PowerShell 7:

```powershell
.\Tools\GmBridge\Build-GmClient.ps1
.\Tools\GmBridge\Mcp\Install-GmMcp.ps1
```

После установки Python-окружения создай локальный поисковый индекс из включённых снимков команд/прототипов и исходников этой ревизии:

```powershell
.\.artifacts\gm-mcp-venv\Scripts\python.exe -X utf8 Tools/GmBridge/Knowledge/build_knowledge.py build
```

Индекс `bin/GmKnowledge/gm.sqlite3` генерируется локально и в Git не хранится. Команда работает без запущенной игры; обновление снимков через `Refresh-GmKnowledge.ps1` — отдельная операция.

MCP зарегистрирован в Codex как `ss14-gm`. Если регистрации нет, установщик поддерживает `-Register`; конфликтующую запись он не перезаписывает. Перед запуском клиента сверь ревизию сервера с `bin/GmClient/gm-build.json`. Для подключения по поручению используй `Start-GmClient.ps1 -ServerAddress <адрес> -AccountName <имя>` после входа в штатный лаунчер. `-Offline` предназначен для изолированной локальной проверки.

`Start-GmClient.ps1` записывает выбранный PID в `bin/GmClient/gm-session.json`. MCP сам не запускает игру. При нескольких подключениях указывай явный `process_id`. API и MCP описаны в [MCP](Mcp/README.md) и [справке GM-навыка](skill/ss14-gm-client/references/api.md). Исторические игровые проверки относятся к указанным в них ревизиям; текущие права и цели проверяются свежим `gm_status`.

Когда требуется видеть окно или выполнять действия указателем, передай `-Visible`. Для фоновых проверок окно остаётся скрытым; `-Headless` отключает графику.

Обычная ивентовая LocalAutomation остаётся отдельным режимом той же основной Goob-папки; порядок её запуска находится в `Tools/LocalAutomation/README.md`.

Ивентовый API ИИ станции включён в [обычный клиент](../StationAiBridge/README.md) этой же сборки. Для него используется `bin/Content.Client`, а `bin/GmClient` предназначен для GM API и MCP.
