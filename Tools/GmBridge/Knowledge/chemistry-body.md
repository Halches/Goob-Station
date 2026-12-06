# Реагенты, трансформация и тело

Восемь способов проверены 28.11.2026 в отдельном локальном раунде `127.0.0.1:12418` на собственных `Beaker`, `Basketball`, `ClothingBackpack` и `MobHuman`. Эффекты подтверждались чтением состояния и, для кисти, игровым вводом. [Снимок результатов](../../../.artifacts/gm-database-completion/body-chem-snapshot.json)

В обычных командах `<net>` — свежий NetEntity без префикса. В Toolshed явно указывай `n<net>` для NetEntity и `e<raw>` для сырого EntityUid. В удалённом VV используй `/entity/<raw>/…`, где `<raw>` — серверный EntityUid. Разреши его из NetEntity через дочерний объект `Transform.Owner` и подтверди совпадение `MetaData.NetEntity`. Для VV с `side=client` нужен `clientUid` из наблюдения `entity`. [Разрешение идентификаторов](../Scenarios/repair_room.py#L187) · [Синтаксис Toolshed](../../../RobustToolbox/Robust.Shared/Toolshed/TypeParsers/EntityTypeParser.cs)

## Раствор Beaker

Цель команд — NetEntity стакана, имя раствора — `beaker`. Читай состояние отдельной сущности из `entity.containers["solution@beaker"]` по путям `Solution/Solution/{Name,Contents,Volume,MaxVolume,Temperature}`. В `Contents` проверяй `ReagentId` и `Quantity`. В тесте пустой стакан вмещал 50 ед.

| Штатная команда | Наблюдение после команды |
| --- | --- |
| `addreagent <net> beaker Water 10` | `Water` 10 ед., объём 10 |
| `addreagent <net> beaker Water -3` | `Water` 7 ед., объём 7 |
| `addreagent <net> beaker Water 3` | Объём снова 10 |
| `setsolutioncapacity <net> beaker 75` | Вместимость 75, объём 10 |
| `setsolutiontemperature <net> beaker 300` | 300 K при 10 ед. воды |
| `setsolutionthermalenergy <net> beaker 3100` | 310 K при 10 ед. воды |
| `setsolutioncapacity <net> beaker 5` | Вместимость 5, в растворе осталось 5 ед. воды |

Значение энергии подбирай по теплоёмкости раствора. В опыте `E = 10 × 310`. После снижения вместимости перечитай состав и объём. Испытание охватывает воду в стакане. [Журнал химии](../../../.artifacts/gm-database-completion/chemistry.jsonl) · [Штатная обработка раствора](../../../Content.Shared/Chemistry/EntitySystems/SharedSolutionContainerSystem.cs)

## Масштаб, поворот и родитель Transform

На свободном `Basketball` выполнили `ent n<ballNet> scale:set [2,3]`, затем `scale:multiply 2` и `scale:multiplywithfixture 2` с тем же селектором. Серверный `ScaleVisuals/Scale` показал `2,3 → 4,6 → 8,12`. Радиус `Fixtures/Fixtures[fix1]/Shape/Radius` был 0.25 при первых двух действиях и 0.50 после третьего. Клиентский `ScaleVisuals/Scale` показал `8,12`. Радиус вернули через `scale:multiplywithfixture 0.5`, затем `scale:set [1,1]` вернул визуальный масштаб. Оба итоговых значения прочитали на сервере. [Журнал масштаба](../../../.artifacts/gm-database-completion/transforms.jsonl) · [Команда scale](../../../Content.Server/Toolshed/Commands/Misc/ScaleCommand.cs)

Для поворота используй удалённый VV `Transform/LocalRotation`. Запись `90` дала `1.5707963267948966 rad` в серверном чтении. При численном сравнении разбирай значение вместе с единицей. Первая проверка остановилась на суффиксе `rad`. Повторное наблюдение подтвердило тот же угол без повторной записи. Затем `ent n<ballNet> tp:into n<backpackNet>` дал рюкзак как `entity.parent` и локальные `0,0` на клиенте. Список контейнеров рюкзака сверили отдельно. В них мяч отсутствовал. В конце отправили `tp:into` на прежний грид и запись исходных локальных координат и угла. [Журнал продолжения](../../../.artifacts/gm-database-completion/transforms_finish.jsonl) · [Сериализация угла](../../../RobustToolbox/Robust.Shared/Serialization/TypeSerializers/Implementations/AngleSerializer.cs) · [Команда tp:into](../../../RobustToolbox/Robust.Shared/Toolshed/Commands/Entities/World/TpCommand.cs)

## Рабочая кисть и правая нога

**Кисть.** На собственном `MobHuman` выполнить `addhand <mobNet> LeftHandHuman`. Сравнить `Hands/Count` и `Hands/Hands` до и после. Из разницы взять ID нового слота, затем выбрать соответствующий `HandButton` по свежему снимку интерфейса и подтвердить `Hands/ActiveHandId`. В прогоне стало три слота вместо двух. Штатный `Use` поместил `Crowbar` в новый слот, а `Drop` опустошил слот и вернул лом на грид. В контейнере плеча обнаружили физическую кисть с `BodyPart.PartType=Hand`, `BodyPart.Symmetry=Left` и связью с телом. Сторону рабочего слота также проверили в `Hands/Hands`. [Подготовка](../../../.artifacts/gm-database-completion/body_prepare.jsonl) · [Исходник addhand](../../../Content.Server/Body/Commands/AddHandCommand.cs) · [Создание рабочего слота](../../../Content.Server/Hands/Systems/HandsSystem.cs)

**Нога.** Проследить `body_root_part → body_part_slot_groin → body_part_slot_right leg` и сохранить NetEntity ноги, паха и стопы. `rmbodypart <legNet>` оставил правый слот паха пустым, связь `BodyPart.Body` у ноги стала `null`, её родителем стал грид, стопа осталась в составе ноги. `addbodypart <legNet> <groinNet> "right leg" Leg Right` вернул ту же ногу и то же поддерево, включая стопу, а `BodyPart.Body` вновь указал на персонажа. Для этой команды родитель — часть тела `GroinHuman`. В этом прогоне наблюдали связи и контейнеры ноги. [Журнал кисти и ноги](../../../.artifacts/gm-database-completion/body_hand_and_leg.jsonl) · [Схема тела человека](../../../Resources/Prototypes/Body/Prototypes/human.yml) · [Исходник addbodypart](../../../Content.Server/Administration/Commands/AddBodyPartCommand.cs)

## Godmode, голод и жажда

**Godmode.** Выбрать отдельного `MobHuman`. При выключенном Godmode `damage Blunt 5 true <mobNet>` поднял `Damageable/TotalDamage` с 0 до 5. После `godmode <mobNet>` появился `GodmodeComponent`, а та же команда урона оставила наблюдаемый урон на 0. Второй `godmode <mobNet>` снял компонент. Суммарный урон после снятия менялся, поэтому для проверки уязвимости тело штатно вылечили до подтверждённого 0 через `ent n<mobNet> rep 1 rejuvenate`. Повторный удар дал 4.98. Это проверка реакции на урон в двух состояниях. Полный медицинский откат не проверялся. [Журнал включения и снятия](../../../.artifacts/gm-database-completion/body_godmode_nutrition.jsonl) · [Повторная проверка уязвимости](../../../.artifacts/gm-database-completion/body_needs_finish.jsonl) · [Система Godmode](../../../Content.Shared/Damage/Systems/SharedGodmodeSystem.cs)

**Голод и жажда.** Команда `setnutrit` действует на текущего актёра аккаунта. Сверь `status.actor` перед изменением. На тестовом теле выполнили `setnutrit hunger Starving` и `setnutrit thirst Parched`, дождались `Hunger/CurrentThreshold=Starving` и `Thirst/CurrentThirstThreshold=Parched`. Команды `setnutrit hunger Okay` и `setnutrit thirst Okay` вернули оба порога в `Okay`. Порог меняется по мере обновления системы. При временном управлении тестовым телом вернуть своего прежнего актёра через `controlmob <originalNet>` и сверить `status.actor`. [Журнал голода и жажды](../../../.artifacts/gm-database-completion/body_needs_finish.jsonl) · [Исходник setnutrit](../../../Content.Server/Nutrition/SetNutrit.cs)
