---
name: ss14-gm-client
description: "Используй для поручений ведущего в раунде SS14 через подготовленный клиент Corvax Goob или Vanilla: админ-команды, VV, UI, карты и ресурсы. Не применять для разработки моста или автономной игры за профессию."
---

# GM-поручения SS14

Применяй [ss14-common](../ss14-common/SKILL.md), если он ещё не прочитан. Выбери сборку из поручения: Goob по умолчанию, Vanilla при явном указании. Используй MCP и клиент **одной** сборки; не переносить PID, снимки, карточки и результаты между ними.

| Сборка | MCP | Исходники и прямой API |
|---|---|---|
| Goob | `ss14-gm` | [GmBridge Goob](<https://github.com/Halches/Goob-Station/blob/local/events-api/Tools/GmBridge/README.md>) |
| Vanilla | `ss14-gm-vanilla` | [GmBridge Vanilla](<https://github.com/Halches/space-station-14/blob/local/events-api/Tools/GmBridge/README.md>) |

## Выполнение

1. Прочитай свежий `gm_status` выбранного подключения. Проверь сервер, сессию, права, персонажа и PID. Если клиентов несколько, передавай этот `process_id` во всех связанных вызовах. Получи свежую цель и курсор; каталог не задаёт текущие цели или права.
2. Для известного действия используй соответствующие штатные каналы. Для неизвестного найди способ через `gm_search` и сверь его с текущей сборкой, затем уточни `capabilities`, `commands` или `completions` у клиента. У Vanilla индекс по исходникам и снимку её локальной пары, без подтверждённых игровых карточек; Goob-процедуры к ней не применяются автоматически.
3. Перед каждым изменением передай наблюдённые `session`, `expected_server` и стабильный уникальный `operation_id`. `gm_batch` принимает готовые аргументы, без подстановки промежуточных результатов. `gm_run_recipe` используй только для зарегистрированного исполнителя той же сборки.
4. Проверь `isError`, квитанцию и игровой эффект свежим чтением. `completed` или `dispatched` сами по себе не доказывают изменение мира. При потере ответа запроси `gm_operation` со старым ID; неизвестное действие не повторяй с новым ID. При смене сессии заново выбери цели.

Для аргументов и результатов читай [API Goob](<https://github.com/Halches/Goob-Station/blob/local/events-api/Tools/GmBridge/skill/ss14-gm-client/references/api.md>) или [API Vanilla](<https://github.com/Halches/space-station-14/blob/local/events-api/Tools/GmBridge/skill/ss14-gm-client/references/api.md>) по выбранной сборке. Для Goob-специфичных особенностей при необходимости читай [native-caveats](<https://github.com/Halches/Goob-Station/blob/local/events-api/Tools/GmBridge/skill/ss14-gm-client/references/native-caveats.md>). Запасной прямой вызов: `Invoke-Gm.ps1` в папке выбранного моста. MCP не запускает игру и не повышает игровые права.
