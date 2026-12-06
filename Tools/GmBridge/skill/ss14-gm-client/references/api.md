# GM API v1

## MCP и прямой API

Поля операций ниже описывают прямой нативный API. MCP передаёт их внутри `arguments`, а контекст изменения — отдельными параметрами инструмента. Здесь и далее успешный ответ MCP означает его `structuredContent` либо эквивалентный JSON текстового блока, без наружной оболочки MCP.

Перед распаковкой проверяй `isError`. При ошибке ответ может содержать обычный текст, а не JSON; наличие `result`, `state` или `native` не гарантируется. Если ответ на изменение потерян или его исход неизвестен, используй сохранённые PID и ID для `gm_operation`, затем читай фактическое состояние. Текст ошибки сам по себе не доказывает отсутствие игрового эффекта.

| Задача | MCP `ss14-gm` | Прямой API через `Invoke-Gm.ps1` |
|---|---|---|
| Статус | `gm_status(process_id)` → поля `processId`, `server`, `session` непосредственно в ответе | `{op:'status'}` → те же поля статуса |
| Наблюдение | `gm_observe(operation, arguments, process_id)` → `{result: <наблюдение>}` | `{op:<операция>, ...поля}` → само наблюдение |
| Изменение | `gm_action(operation, arguments, process_id, expected_server, session, operation_id)` → запись MCP с `state` и нативной квитанцией в `native` | `{op:<операция>, ...поля, session, operationId}` → нативная квитанция с `id` и `status` |
| Прежняя квитанция | `gm_operation(operation_id, process_id)` → сохранённая запись MCP и доступная нативная квитанция; действие не отправляется повторно | `{op:'operation', operationId:<прежний ID>}` → прежняя нативная квитанция |
| Пауза/продолжение | `gm_control` с `action:'pause'`, `'stop'` или `'resume'`, наблюдёнными `expected_server`, `session` и собственным стабильным `operation_id` | `{op:'control', action:'pause'/'stop'/'resume', session}`; это управляющий ответ, а не обычная квитанция изменения |
| Отмена задания | `gm_control` с `action:'cancel'`, тем же контекстом, собственным `operation_id` и отдельным `target_operation_id` нативного задания | `{op:'control', action:'cancel', session, operationId:<ID отменяемого задания>}` |

В MCP передавай один выбранный `process_id` во все связанные вызовы. Для изменения `expected_server` должен совпадать с наблюдённым `server`, а `session` — с наблюдением, по которому выбраны цели. В `arguments` изменяющей операции не передавай `op`, `session` или `operationId`. MCP требует явный стабильный `operation_id`; только PowerShell-обёртка может создать `operationId`, если он не задан. После неизвестного результата сохраняй прежние PID и ID для восстановления квитанции.

`gm_batch` принимает до 32 явных шагов `{operation, arguments, operation_id?}`; каждому изменяющему шагу нужен свой ID. Сервер, сессия и PID задаются для пакета целиком. Подстановки результатов между шагами нет: если второй шаг использует найденный первым ID, сначала получи и прочитай наблюдение отдельным вызовом. Ошибка, ожидание завершения, смена контекста или исчерпание бюджета пакета останавливают следующие шаги; уже выполненные эффекты не откатываются.

Состояние MCP `completed` означает завершение обработки квитанции. Проверяй `native.status` и фактический эффект; даже `verified` подтверждает только указанное условие. После паузы/продолжения прочитай новый статус: токен сессии изменяется. Отмена готового сценария нацеливается на нужное нативное задание из его отчёта, а не на ID общей записи рецепта.

Пользовательский текст передавай в MCP структурированными аргументами. UTF-8 JSON-файл и `-RequestFile` нужны для безопасной передачи произвольного текста через запасной PowerShell-путь.

## Прямой транспорт

Transport: current-user Windows named pipe `SS14.Gm.<PID>`, one UTF-8 JSON line per connection. Reply: `{ok,result}` or `{ok:false,code,error}`. `Invoke-Gm.ps1 -ProcessId <PID> -Request <hashtable>` returns result or throws a transport/request error. Use `-RequestFile <absolute-json-path>` for arbitrary text. `-Wait` polls a mutation receipt; it never resends the mutation.

Changed state requests require explicit `session` from the observation that selected their targets and a unique `operationId`. The wrapper generates only the ID if omitted; it refuses missing session. Retrieve receipts with `operation` without resending the mutation. Receipts expose `id`, `session`, `status`, timestamps, `result`, `evidence`, `error`. States: pending/running/dispatched/verified/denied/failed/cancelled/unknown. Only verified includes an actual checked condition; Codex must still evaluate whether it satisfies the user's complete request. Receipts and pause survive disconnect/reconnect within the same process.

## Discovery and observations

| op | Fields | Result |
|---|---|---|
| status | — | PID, server, connection, actor NetEntity, session, admin flags, paused/permitted, event cursor, journal directory |
| capabilities | — | Versioned operations and native constraints |
| commands | filter?, offset?, limit? | Runtime name, description, help, known allowed flag and server indicator |
| completions | command | Native completions for the command/partial arguments |
| players | filter?, limit? | Native admin player catalogue: account, character, session ID, NetEntity, connected/ghost/current-round state |
| entities | filter?, component?, map?, offset?, limit? | `{source:'client-transmitted',items:[...]}`; does not invent off-PVS visibility |
| entity | entity? | Description of a transmitted entity; defaults to attached actor |
| map.read | grid NetEntity, bounds [minX,minY,maxX,maxY] | Inclusive grid-local tile rectangle, at most 4096 cells; transmitted entities and grid transform |
| prototypes | kind?='entity', filter?, offset?, limit? | IDs/type of locally loaded native prototypes |
| observe | after?=0, ui?=true | status, event delta, players, pending files and optional fresh UI snapshot |
| wait | after, timeoutMs?<=20000 | Event delta; `resyncRequired` means history was lost/reset and state needs rereading |
| screenshot | — | Native client screenshot path, timestamp and dimensions |
| operation | operationId | Existing local receipt; never dispatches again |
| operations | limit? | Recent local receipts |

## Commands

`console`: `command`, `remote?`. Ordinary mode uses native client dispatch, including client UI commands and normal forwarded commands. With `remote:true`, sends a native server command/Toolshed expression without pretending to know all server-side permission outcomes. A leading `>` selects the same remote mode. Receipt includes the pre-dispatch event cursor. Remote output is uncorrelated with operation IDs; use observations/state as proof.

## View Variables

- `vv.open`: select by `entity` NetEntity, optional `component` using the fullName returned by components; or `system`, `ioc`, `path`. Returns opaque `handle`, metadata and advertised traits. Request only data matching those native traits: Members, Entity or Enumerable. To descend, pass `parent` handle plus `member` index and/or `index` of an enumerable entry.
- `vv.data`: `handle`, `kind?='members'`. Members contain server-provided index, name, type, editable flag and value/reference description. Other kinds: `components`, `validComponents`, `prototypes` with `variant`, `enumerable` with `from`, `limit`, `refresh`.
- `vv.close`: `handle`.
- `vv.read`/`vv.list`: `path`, `side?='server'`; list also accepts `limit`.
- `vv.write`: `path`, serialized native VV `value`, optional `side='client'`. Server acknowledgement still requires readback.
- `vv.readMany`: `paths` (1–512 nonempty strings), `side?='server'`, optional current `session`. Returns `{items:[{path,value:string|null}]}` in request order, preserving duplicate paths and native null values. Pipelines at most 16 native requests, with a total 20-second deadline and context/permission checks between waves. An error fails the observation rather than fabricating a value.
- `vv.writeMany`: `items:[{path,value}]` (1–512 unique nonempty paths; values are serialized native VV strings), `side?='server'`. Requires the normal mutation session/operationId and `vvwrite` permission. Returns `{acknowledged:true,count}` after native acknowledgements; read the resulting state to verify effect. Preserve the native type's serialized format: `Vector2` in this build is the scalar `1.2,3.4`, not a YAML list; arrays such as gas moles use their own serializers. No retry occurs on error, timeout, cancellation or a context change; a partial mutation is unknown.
- `vv.invoke`: `path`, native `arguments` string, optional `side='client'`.
- `vv.modify`: `handle`, `member` index, scalar JSON `value`, optional `reinterpret`. This is the existing property-editor protocol; read `vv.data` afterward. For complex values use native VV path serialization or its UI editor.

Remote `/entity/<uid>` paths use the server's local UID. Prefer NetEntity selectors; they explicitly resolve on the server.

## Grid snapshots and placement

`map.read` takes `grid` NetEntity and inclusive integer `bounds:[minX,minY,maxX,maxY]` (ordered, at most 4096 cells). Returns `{grid,map,mapId,rotation,worldX,worldY,tileSize,source,tiles,entities,gas}`. `map` is the map NetEntity; `rotation` is radians. Tiles contain `{x,y,id,typeId,space}`: `id` is the definition ID, `typeId` its raw numeric tile type, and `space` is `ContentTileDefinition.MapAtmosphere`, including nonzero space-leaking types such as lattice. Entities contain `{entity,prototype,x,y,anchored,components:[className]}` in grid-local coordinates. Only currently transmitted entities on that grid are included; an absence does not prove a remote room is empty. `gas` supplies the compiled oxygen/nitrogen indices, padded array `slots`, `cellVolume` and `gasConstant`.

`placement` is a mutation with `parent` NetEntity, `positions:[{x,y}]` (1–512 unique finite points), exactly one of `tile` definition ID or `prototype` entity ID, and optional native compass `direction` (default `South`; tile directions must be cardinal). Parent must be a transmitted MapGrid or map entity on the attached GM's map. Points are explicit coordinates relative to that parent, normally tile centres such as `{x:2.5,y:4.5}` for tile `(2,4)` on a unit grid. A map parent supports creating the first isolated fixture tile; read its resulting grid and use that grid as parent for subsequent tiles to avoid fragmented grids.

Placement requires native admin placement permission, validates the whole input before dispatch, uses the prototype's native placement mode (or `AlignTileAny` for tiles), and calls `PlacementManager.BeginPlacing`, sets explicit `EntityCoordinates` and invokes native `HandlePlacement` for each point, then clears the mode. It retains native range checks/server authorization, disables entity replacement and never edits map tiles directly. Returns `{dispatched:true,count,parent,verify}`; count is requested positions, because native placement may skip unchanged/pending tiles or the server may reject a request. Verify through `map.read` or other native state. Client-only/UI temporary state is cleared even after an error; dispatched effects are not rolled back.

## UI and input

`ui`: optional filter/uiFilter, offset, limit. Returns snapshot, lifetime, root count and controls with opaque id, type/name/text/tooltip, window, geometry, focus and disabled state. No GM panels are excluded. Refresh invalidates older snapshot handles.

`ui.act`: snapshot, id and action:
- click/rightClick/doubleClick: native mouse dispatch after live hit testing;
- focus, setText with text: normal editable field events;
- `scroll`: `x`/`y` — величина прокрутки; `drag`: `x`/`y` — конечные пиксельные координаты в окне выбранного элемента.

Для нестандартных элементов используй `input` с `kind`:
- `pointer`: пиксельные `x`/`y`, необязательный `window` — ID игрового окна, по умолчанию 1;
- `scroll`: величины прокрутки `x`/`y`;
- `text`: строка `text`;
- `key`: нативное имя `key`, `action: tap/down/up`;
- `function`: имя `function` из `bindings`, `action: tap/down/up`, цель `entity` либо локальные `x`/`y`.

Для `key` и `function` действие по умолчанию — `tap`: нажатие и отпускание в одном вызове, `holdMs` при нём игнорируется. Только `down` использует `holdMs` — по умолчанию 1000 мс, с ограничением от 1 до 5000 мс; `up` отпускает ввод раньше срока. Если нужен удерживаемый ввод, используй `down`, затем наблюдение и при необходимости `up`. Пауза, отмена и смена сессии освобождают удерживаемый синтетический ввод.

Читай `bindings` для фактических клавиш и функций; отдельного списка разрешённых GM-функций нет. В `function` цель `entity` задаёт координаты самой цели. Без `entity` переданные `x`/`y` относятся к родителю актора, а при отсутствии координат используется позиция актора.

## Files and resources

- `files`: pending native file requests, with id/kind/filters.
- `files.reply`: id and absolute path; null path cancels the dialog. Open requires an existing file; save requires an existing destination directory. The native operation opens the stream normally.
- `prototype.load`: text or absolute path, optional kind and expectedIds. Check `commands` for loadprototype permission first. If all expected IDs are new, their appearance after rebroadcast can verify acceptance. Replacement uploads cannot be uniquely acknowledged by ID alone; inspect expected properties afterward.
- `resources.upload`: `path` — абсолютный путь к файлу или папке, `relative` — непустой виртуальный путь без начального `/` и сегментов `.`/`..`. Для файла `relative` включает имя файла, для папки задаёт корень с сохранением вложенных путей. Требуются нативное право `uploadfolder` и включённая серверная загрузка; сервер также проверяет право `uploadfile`. Используется штатная передача ресурсов, обход папок пропускает reparse points. Отправка не доказывает доступность ресурса на сервере: проверь его фактическое использование.

Размер каждого файла сверяй с фактическим `netres.limit` в десятичных МБ: лимит × 1 000 000 байт. При значении 25 это 25 000 000 байт на файл. Известное расхождение текущего моста: `GmNative.Upload` предварительно считает размер через 1024², поэтому может пропустить файл, который сервер затем отвергнет. Успешная предварительная проверка моста не подтверждает соблюдение серверного лимита; при `netres.limit <= 0` ограничение размера отключено.

Use existing commands/UI for map loading, grid editing, game rules, roles, announcements, logs and other GM functions; discover their current names/help instead of adding an API operation per command. Server-side map saves remain server-side unless that build offers an export.

## Control

`control` action pause/stop/resume; action cancel additionally requires operationId. Pause/resume changes the session token. The local emergency pause key is Ctrl+Shift+F11. The bridge adds no server code or privileges; existing permitted server commands retain their normal effects.

`connection` action disconnect or connect. Connect takes resolved native game `server` endpoint, launcher `account` (or `-` for the isolated offline fixture), optional published `publicKey`. This control operation requires session/operationId and works while paused/disconnected; it does not resume GM actions. Use Start-GmClient.ps1 for initial resolution of `/info`, connect_address, public key and compatibility. Disconnected `status`, `control`, `wait`, `operation` and `operations` remain available.

Updated clients advertise `controlSessionGuard:true` in connected and disconnected status. For `control`, an explicitly supplied `session` is validated atomically with pause/resume or cancellation-target capture; an old token is rejected without that control effect. Legacy calls without this optional field remain compatible. MCP always supplies the token and refuses control on clients without this feature. Native cancellation uses `operationId` as the target job ID; MCP's `gm_control` therefore has a separate request `operation_id` and `target_operation_id`.
