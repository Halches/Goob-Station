# Нативные VV, очередь, прототипы и управление телом

Четыре сценария проверены 28.11.2026 через MCP на отдельной локальной паре `127.0.0.1:12418`. Для нового прогона брать `session`, активного актёра и права из свежего `gm_status`, цели из текущего мира. Каждому изменению назначать стабильный `operation_id`. [Сводка доказательств](gm-completion-verification.json)

## `vv.invoke` — вызов штатного метода

На собственной расходной сущности подтвердить NetEntity на клиенте и сырой серверный UID через удалённый VV. Отправить через `gm_action` (`console`, `remote=true`) `vvinvoke /entity/<serverUid>/QueueDelete`. Для этого метода дополнительные аргументы не нужны. Проверить исчезновение `/entity/<serverUid>/MetaData/NetEntity` в удалённом VV и отсутствие исходного NetEntity в клиентском `entities`.

В прогоне отдельный `Crowbar` исчез на сервере и в клиентском каталоге. Для других методов проверять доступность конкретного VV пути, типы аргументов и эффект вызова. [Регистрация `QueueDelete`](../../../RobustToolbox/Robust.Shared/ViewVariables/ViewVariablesManager.TypeHandlers.cs)

## `control.cancel` — отмена ожидающей операции

Вызвать `gm_control` с `action=cancel`, исходным ID цели в `target_operation_id` и отдельным ID запроса в `operation_id`. Прочитать нативную квитанцию цели через `gm_operation`. В проверенной сборке отменённая цель может прийти в MCP-обёртке `isError`. Для сверки того же ID использовать `gm_batch` с исходными `expected_server` и `session` и единственным шагом `{"operation":"operation","arguments":{"operationId":"<targetId>"}}`. Сверить `status=cancelled`, `error="Cancelled before dispatch."` и фактическое состояние цели.

В прогоне `vv.writeMany` с `wait_ms=0` удерживал очередь, пока записывал обратно 162 исходных значения газа в собственном помещении. Операция изменения угла отдельного `Basketball` получила статус `pending`, затем её отменили. Угол на сервере остался `0 rad`, в журнале цели сохранилась квитанция отмены до отправки. Поздний запрос отмены уже завершённого пакета сохранил его квитанцию `dispatched`. Сетевые настройки не менялись. [Нативная очередь и статусы](../Core/GmSession.cs)

## `prototype.find` — кэш и текущая сборка

Найти точный ID через `gm_search` с `kind=entity`. Полные метки `meta.abstract` и `meta.runtimeAvailable` можно прочитать локально через `python -X utf8 Tools/GmBridge/Knowledge/build_knowledge.py search <ID> --kind entity --limit 1`. Затем вызвать `gm_observe` `prototypes` с `kind=entity` и `filter=<ID>` и искать точное совпадение `id` среди результатов. Если рядом есть подходящая сущность, сверить её поле `prototype` через `entity`.

Точный поиск нашёл `Beaker` и `BaseItem` в кэше. `Beaker` присутствовал в текущем списке прототипов, а у существующей колбы `entity.prototype` был равен `Beaker`. Для `BaseItem` кэш показал `abstract=true`, `runtimeAvailable=false`, а запрос к текущему списку вернул `[]`. Кэш помогает найти определение. Доступность ID для текущей сборки проверяется отдельным запросом.

## `mind.sentient` — подготовка и управление телом

На свободном теле выполнить `makesentient <NetEntity>` и проверить `MindContainerComponent`. Если нужно присоединиться к телу, сохранить NetEntity исходного актёра, выполнить `controlmob <NetEntity>` и сверить `gm_status.actor`. Проверить движение обычным вводом, сравнив серверный `Transform/LocalPosition` до и после. Для удержания движения используется `input {"kind":"function","function":"MoveRight","action":"down","holdMs":350}`. `tap` сразу отпускает клавишу, даже если задан `holdMs`. Для возвращения применить `controlmob <originalActorNet>` и подтвердить исходного актёра.

В прогоне на собственном `MobHuman` без разума предварительно сняли `MindContainer` через `rmcomp` и подтвердили отсутствие компонента. `makesentient` вернул компонент до отдельной передачи управления, а `MindContainer/Mind` остался пуст. После `controlmob` удерживаемый ввод изменил серверную координату X с `7.5` до `7.721543`. Управление возвращено исходному оператору. Отдельная попытка изменить гравитацию через поля грида оставила `Weightless=true`. Исходные флаги возвращены в `false/false`, проверка движения от них не зависит. [Команда `makesentient`](../../../Content.Server/Mind/Commands/MakeSentientCommand.cs)
