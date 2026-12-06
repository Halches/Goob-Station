import json
from pathlib import Path
import unittest

import lookup

HERE = Path(__file__).parent


def read(name):
    return json.loads((HERE / name).read_text(encoding='utf-8'))


class CatalogFunctionEvidenceTests(unittest.TestCase):
    def test_route_dates_come_from_actual_native_journals(self):
        proof=read('catalog-functions-verification.json');cards={r['id']:r for r in read('recipes.json')};root=HERE.parents[2]
        journals={Path(s['path']).stem:root/s['path'] for s in proof['sources']}
        for key in proof['appliedRecipeIds']:
            case=next(n for n,c in proof['cases'].items() if c['status']=='passed' and key in c.get('recipeIds',[]))
            with journals[case].open(encoding='utf8') as f:date=json.loads(next(f))['at'][:10]
            self.assertIn(f'{case}; isolated MCP12419,{date}',cards[key]['testedCase'])

    def test_new_routes_are_searchable_with_scope(self):
        requests = {
            'светошумовая граната ослепление': 'item.grenade.flash.payload',
            'дымовая граната облако': 'item.grenade.smoke.payload',
            'разрывная граната взрыв': 'item.grenade.explosive.payload',
            'шприцем ввести раствор живому персонажу': 'item.syringe.patient.inject',
            'шприцем взять кровь': 'item.syringe.patient.draw',
            'смешать инапровалин': 'chemistry.reaction.inaprovaline',
            'получить бикаридин': 'chemistry.reaction.bicaridine',
            'ввести смесь лекарств': 'item.medicine.mixed.injection',
            'ID консоль авторизация': 'access.id.console.authorization',
            'ID консоль изменить имя': 'access.id.console.edit',
            'PDA заменить карту': 'item.pda.card',
            'PDA включить фонарик': 'item.pda.flashlight',
            'PDA вернуть ручку': 'item.pda.pen',
            'стыковать порты шаттлов': 'shuttle.dock.manual',
            'расстыковать шаттлы': 'shuttle.undock.console',
            'разделить стак стали': 'item.stack.split.merge',
            'снять наручники': 'item.handcuffs.apply.release',
            'съесть яблоко': 'item.food.eat',
            'выпить воду из бутылки': 'item.drink.water',
            'написать текст на бумаге': 'item.paper.write',
            'поставить печать на бумагу': 'item.paper.stamp',
            'зажигалкой поджечь': 'item.lighter.ignite',
            'потушить огонь огнетушителем': 'item.extinguisher.safety.quench',
            'восстановить целого персонажа rejuvenate': 'body.rejuvenate.intact',
            'РСУ построить стену': 'item.rcd.wall.build.deconstruct',
            'этикетировщиком снять надпись': 'item.labeler.apply.remove',
            'снять кабельные стяжки': 'item.cablecuffs.break.release',
            'фонарь действие на панели': 'item.flashlight.hand.verb.action',
            'Lighter включить с пола': 'item.toggle.world.verb',
            'C4 выбрать задержку таймера': 'item.timer.native.options',
            'мазь самолечение ожог': 'item.ointment.self',
            'инвентарь слот перчатки надеть': 'item.inventory.ui.equip.remove',
            'комбез снять куртку': 'item.clothing.fold.worn',
            'ящик закрыть через verb': 'item.crate.open.close.verb',
            'рюкзак открыть из руки': 'item.storage.hand.open',
            'рюкзак извлечь через сетку': 'item.storage.ui.extract',
            'батарея прибора извлечь': 'item.cell.slot.eject.insert',
            'шприц выбрать дозу': 'item.syringe.dose.verb',
            'винтовка режим стрельбы полуавто': 'item.gun.mode.verb',
            'магазин Lecter извлечь': 'item.magazine.eject.verb',
            'аммиак разложение очистить воздух': 'atmos.rot.ammonia.cleanup',
            'баллон действие подача воздуха': 'item.gas.internals.action',
            'баллон точно открыть клапан через verb': 'item.gas.valve.exact.verb',
            'инструмент открыть через verb воспроизведение музыки': 'item.instrument.open.verb',
            'музыка MIDI повтор зациклить': 'item.instrument.loop',
            'музыка MIDI каналы очистить восстановить': 'item.instrument.channels',
            'музыкальные инструменты присоединить к группе': 'item.instrument.band',
            'анализатор здоровья сканировать пациента': 'item.health.analyzer.scan',
            'анализатор здоровья режим органы химикаты': 'item.health.analyzer.modes',
            'анализатор выбрать часть тела грудь': 'item.health.analyzer.part',
            'анализатор здоровья выйти из радиуса': 'item.health.analyzer.range',
            'дефибриллятор реанимировать умершего': 'item.defibrillator.revive',
            'двуручный предмет занять освободить руки': 'item.multihand.hold.release',
            'стул сесть встать самому': 'furniture.chair.self.buckle',
            'стул перетащить персонажа усадить': 'furniture.chair.guest.buckle',
            'ящик тащить идти отпустить': 'entity.pull.walk.release',
            'ящик verb перестать тащить': 'entity.pull.verbs',
            'шкаф доступ капитанская карта': 'storage.locker.access',
            'шкаф закрыть персонажа освободить': 'storage.locker.capture.release',
            'автолат изготовить монтировку': 'machine.lathe.fabricate',
            'автолат сталь загрузить извлечь': 'machine.materials.insert.eject',
            'микроволновка загрузить выгрузить тесто': 'machine.microwave.load.eject',
            'микроволновка приготовить хлеб из теста': 'machine.microwave.bread',
            'измельчитель выжать яблочный сок': 'machine.grinder.juice',
            'измельчитель размолоть яблоко реагенты': 'machine.grinder.grind',
            'измельчитель вставить извлечь мензурку': 'machine.grinder.beaker',
            'измельчитель автоматический режим загрузка': 'machine.grinder.automode',
            'каталка развернуть сложить в руку': 'item.foldable.deploy.pickup',
            'каталка закрепить перевезти пациента': 'item.rollerbed.patient',
            'бита взять в две руки': 'item.wield.verbs',
            'несбрасываемый предмет снять запрет сброса': 'item.unremoveable.release',
            'магическая метла сесть слезть сложить': 'vehicle.broom.mount.dismount',
            'боевой режим включить выключить действие': 'body.combat.action',
            'бита урон одной двумя руками': 'item.melee.wield.damage',
            'торговый автомат выдать товар клавиатура': 'machine.vending.vend',
            'торговый автомат пополнить запас комплект': 'machine.vending.restock',
            'панель автомата открыть закрыть отвёрткой': 'machine.panel.screwdriver',
            'торговый автомат скрытый ассортимент': 'machine.vending.contraband',
            'рюкзак переставить предмет внутри сетки': 'item.storage.ui.rearrange',
            'рюкзак повернуть предмет внутри сетки': 'item.storage.ui.rotate',
            'рюкзак сохранить место предмета': 'item.storage.ui.saved.location',
            'мешок мусора собрать один предмет': 'item.storage.quick.insert',
            'мешок мусора собрать область': 'item.storage.area.insert',
            'мешок мусора высыпать на землю': 'item.storage.dump.floor',
            'провода открыть инструментом панель': 'item.wires.native.open',
            'мультитул импульс контакты провода': 'item.multitool.wires.pulse',
            'кусачки разрезать восстановить провод': 'item.wirecutters.cut.mend',
            'РСУ построить стальной пол': 'item.rcd.floor.build',
            'РСУ пополнить картриджем материя': 'item.rcd.ammo.refill',
            'РСУ снять стальной пол до покрытия': 'item.rcd.floor.deconstruct',
            'химмастер перенести раствор буфер': 'machine.chemmaster.transfer',
            'химмастер создать таблетки дозировка': 'machine.chemmaster.pills',
            'химмастер наполнить бутылку': 'machine.chemmaster.bottle',
            'химмастер уничтожить остатки': 'machine.chemmaster.discard',
            'химмастер вставить извлечь ёмкости': 'machine.chemmaster.slots',
            'ручная вспышка заряды использовать': 'item.flash.native.uses.empty',
            'выключенная дубинка урон стамина': 'item.stunbaton.off.strike',
            'дубинка шокер включить ударить': 'item.stunbaton.activate.hit',
            'сварка включить расход топлива': 'item.welder.toggle',
            'сварка заправить топливный бак': 'item.welder.native.refill',
            'швабра набрать воду ведро': 'item.mop.native.refill',
            'швабра убрать кровь лужа': 'item.mop.native.clean',
            'слив вылить грязную швабру': 'item.drain.native.empty',
            'автолат отменить очередь партия': 'machine.lathe.queue.delete',
            'автолат прервать текущее изделие': 'machine.lathe.current.abort',
            'GPS задать имя прибор': 'item.gps.native.name',
            'GPS выбрать цель координаты сбросить': 'item.gps.native.track',
            'GPS скрыть метку вернуть передачу': 'item.gps.native.visibility',
            'GPS подать сигнал бедствия': 'item.gps.native.distress',
            'Т лучевой сканер показать кабель': 'item.tray.native.reveal',
            'Т лучевой сканер радиус': 'item.tray.native.range',
            'газоанализатор воздух комната': 'item.gas.analyzer.ambient',
            'газоанализатор просканировать баллон': 'item.gas.analyzer.tank',
            'газоанализатор потерял цель дистанция': 'item.gas.analyzer.range',
            'счётчик Гейгера включить фон': 'item.geiger.native.toggle',
            'счётчик Гейгера обнаружить источник': 'item.geiger.native.measure',
            'оставить отпечаток на бумаге': 'item.forensics.native.touch',
            'криминалистический сканер прочитать отпечаток': 'item.forensic.native.scan',
            'криминалистический сканер напечатать заключение': 'item.forensic.native.print',
            'криминалистический сканер очистить результат': 'item.forensic.native.clear',
            'криминалистическая пластинка снять отпечаток': 'item.forensic.pad.sample',
            'криминалистическая пластинка сравнить образец': 'item.forensic.pad.compare',
            'мылом удалить отпечатки': 'item.forensics.native.clean',
            'мешок для улик упаковать запечатать': 'item.evidence.bag.seal',
            'сканер содержимое запечатанного мешка': 'item.forensic.bag.scan',
            'мешок для улик вскрыть вернуть предмет': 'item.evidence.bag.unseal.recover',
            'датчики комбинезона переключить режим': 'item.suit.sensor.modes',
            'датчики комбинезона носитель надеть снять': 'item.suit.sensor.wearer',
            'ЭМИ граната отключить датчики восстановить': 'item.grenade.emp.payload',
            'перчатки мешают пластинкой снять отпечаток': 'item.forensic.pad.gloves.block',
            'перчатки оставляют волокна вместо отпечатков': 'item.forensics.gloves.traces',
            'мешок бумажная этикетка прикрепить снять': 'item.paper.label.attach.detach',
            'ДНК пустая мензурка после крови': 'item.forensics.dna.retained',
            'криминалистический сканер ДНК кровь лужа': 'item.forensic.dna.solution.scan',
            'ножом разрезать простыню на ткань': 'item.tool.sharp.cut',
            'разделать простыню через меню': 'item.tool.sharp.butcher.verb',
            'белая простыня костюм призрака': 'item.bedsheet.ghost.costume',
            'стальная плитка уложить пол': 'item.floor.tile.native.place',
            'монтировкой снять покрытие вернуть плитку': 'item.floor.tile.native.pry',
            'развернуть ковёр из рулона': 'item.carpet.native.place',
            'разрезать развёрнутый ковёр ткань': 'item.carpet.native.cut',
            'Viper пистолет выстрелить патрон стена урон': 'item.gun.native.fire',
            'Viper затвор открыть закрыть': 'item.gun.native.bolt',
            'Viper передёрнуть затвор досылание': 'item.gun.native.rack',
            'Viper магазин извлечь вставить несовместимый калибр': 'item.gun.magazine.eject.insert',
            'Viper режим огня полуавто авто переключить': 'item.gun.native.mode',
            'игральные кости кубик бросить d10 процентная': 'item.dice.native.roll',
            'карты колода перемешать тасовать': 'item.cards.deck.shuffle',
            'карты колода все лицом вверх вниз перевернуть': 'item.cards.deck.faces',
            'карты колода разделить пополам соединить половины': 'item.cards.deck.split.join',
            'карты колода вытянуть верхнюю карту вернуть': 'item.cards.deck.draw.return',
            'карта одиночная в руке перевернуть лицо': 'item.cards.single.flip',
            'карты рука две набрать вытянуть перевернуть вернуть': 'item.cards.hand.draw.flip.return',
            'упаковка оборудования распаковать мультитул химическая плитка': 'item.flatpack.native.unpack',
            'сварка стекло бутылка лампочка переплавить переработать': 'item.tool.refine.glass',
            'мелок нарисовать символ синий декаль граффити': 'item.crayon.native.draw',
            'мелок один штрих последний заряд израсходовать': 'item.crayon.native.last_charge',
            'мыло убрать рисунок декаль граффити следы пол': 'item.soap.floor.decal.clean',
            'карта агента скопировать доступы ID теги объединить': 'item.agent.id.copy',
            'карта агента имя должность номер редактировать настроить': 'item.agent.id.edit',
            'карта агента значок иконка адвокат сменить': 'item.agent.id.icon',
            'станция тестовая контекст создать привязать отвязать грид': 'station.native.test_context',
            'наличные деньги кредиты пополнить бюджет карго депозит': 'item.cash.native.deposit',
            'тянуть перетаскивать ящик предмет отпустить': 'item.pull.native.attach.release',
            'взобраться стол залезть слезть сойти': 'body.climb.native.table',
            'ручной сканер массы батарея открыть окно радар': 'item.handheld.radar.cell.ui',
            'сканер массы вынуть батарею извлечь закрытие окна': 'item.handheld.radar.cell.eject',
            'мешок для тела лежащий стоящий упаковать закрыть': 'item.bodybag.native.posture.filter',
            'СЛР CPR крит асфиксия': 'body.cpr.native.critical.recover',
            'револьвер барабан следующее гнездо прокрутить': 'item.revolver.native.cycle',
            'револьвер барабан раскрутить вращать случайный индекс': 'item.revolver.native.spin',
            'револьвер разрядить выгрузить вынуть патроны': 'item.revolver.native.unload',
            'револьвер зарядить один патрон вставить': 'item.revolver.native.reload.single',
            'револьвер спидлоадер быстро зарядить': 'item.revolver.native.reload.speedloader',
            'джетпак ранцевый двигатель включить выключить': 'item.jetpack.native.toggle.space',
            'джетпак топливо газ расход без движения стоять': 'item.jetpack.native.idle.fuel',
            'джетпак лететь полёт перемещение космос': 'item.jetpack.native.move',
            'EVA костюм шлем вакуум защита давление холод': 'item.eva.native.vacuum.protection',
            'магботы магнитные ботинки включить невесомость': 'item.magboots.native.toggle.worn',
            'магботы снять включённые магнитные сапоги': 'item.magboots.native.unequip.active',
            'банановая кожура поскользнуться падение': 'item.slippery.native.trip.control',
            'магботы защита от скольжения NoSlip': 'item.magboots.native.slip.protection',
            'радиоактивный предмет изменить интенсивность': 'item.radiation.source.component.control',
        }
        requests.update({
            'голографический проектор поставить мокрый пол заряд': 'item.holoprojector.native.place',
            'голографический знак занятый тайл повторно': 'item.holoprojector.native.duplicate.reject',
            'голографический проектор вне досягаемости': 'item.holoprojector.native.range.reject',
            'голографический проектор без батареи вернуть батарею': 'item.holoprojector.native.cell.refusal.reinsert',
            'голографический проектор сменить SignProto ChargeUse': 'item.holoprojector.native.configure.existing',
            'голографический знак исчезновение таймер 90': 'item.holoprojector.native.expiry',
            'проектор барьеров варианты расход заряда': 'item.holoprojector.native.variants.filled',
            'пустые проекторы варианты отказ': 'item.holoprojector.native.variants.empty',
        })
        requests.update({
            'переключаемый инструмент полный цикл режимов': 'item.multipletool.native.cycle',
            'магнитная сумка подходящий предмет фильтр расстояние': 'item.magnet.native.pickup.filters',
            'магнитная сумка выключить остановить подбор': 'item.magnet.native.off.control',
            'магнитная сумка объединить стаки автоматически': 'item.magnet.native.stack.merge',
            'магнитные сумки варианты автоматический подбор': 'item.magnet.native.variants.pickup',
            'MaterialBag XenoborgMaterialBag нет ItemToggle вручную': 'item.magnet.native.missing.toggle.manual',
        })
        requests.update({
            'пинпоинтер привязать предмет фильтр': 'item.pinpointer.native.link.filter',
            'пинпоинтер включён нельзя перепривязать': 'item.pinpointer.native.active.retarget.reject',
            'пинпоинтер выключить сменить цель направление': 'item.pinpointer.native.retarget.off',
            'пинпоинтер достигнуто близко средне далеко': 'item.pinpointer.native.range.bands',
            'пинпоинтер потерял цель перепривязать восстановить': 'item.pinpointer.native.target.loss',
            'пинпоинтер Universal Contractor привязать человека': 'item.pinpointer.native.variants.human',
            'ядерный пинпоинтер автоматически ближайший диск': 'item.pinpointer.native.automatic.disk',
        })
        requests.update({
            'энергетические предметы маячки включить выключить': 'item.energysword.native.toggle.variants',
            'энергетический меч маячок изменить цвет палитра': 'item.energysword.native.palette.static',
            'энергетический меч RGB радужный выключить': 'item.energysword.native.palette.rgb',
            'BananiumSword ToySword отсутствует палитра': 'item.energysword.native.palette.missing.ui',
            'энергокинжал ручка Handle false обычное использование': 'item.energydagger.native.handled.use.override',
        })
        for query, expected in requests.items():
            with self.subTest(query=query):
                result = lookup.lookup(query)['results']
                self.assertTrue(result)
                self.assertEqual(expected, result[0]['key'])
                self.assertTrue(result[0]['scope'])

    def test_new_cards_have_exact_passed_cases_and_global_work_remains_open(self):
        proof = read('catalog-functions-verification.json')
        cards = {c['id']: c for c in read('recipes.json')}
        passed = {key for c in proof['cases'].values() if c['status'] == 'passed'
                  for key in c.get('recipeIds', [])}
        self.assertEqual(set(proof['appliedRecipeIds']), passed)
        self.assertEqual(220, len(passed))
        for key in passed:
            self.assertEqual('in_game', cards[key]['verification'])
            self.assertIn('catalog-functions-verification.json', cards[key]['evidence'])
        self.assertEqual('in_progress', read('catalog-progress.json')['overallStatus'])
        self.assertFalse(proof['externalCorvaxUsed'])
        self.assertFalse(proof['serverAutomation'])

    def test_welder_proof_conserves_native_refill_and_includes_negative_controls(self):
        e=read('catalog-functions-verification.json')['evidence'];volume='Solution/Solution/Volume'
        self.assertTrue(all(e['welderNativeOn'].values()))
        self.assertTrue(all(v is False for v in e['welderNativeOff'].values()))
        self.assertLess(e['welderNativeFuelAfterBurn'][volume],e['welderNativeFuelAfterOn'][volume])
        self.assertEqual(e['welderNativeOffFuel'],e['welderNativeOffStable'])
        self.assertEqual(e['welderNativeOffFuel'],e['welderNativeEmptySourceRefusal']['tool'])
        self.assertEqual(0,e['welderNativeEmptySourceRefusal']['tank'][volume])
        missing=100-e['welderNativeOffFuel'][volume]
        self.assertEqual(missing,1500-e['welderNativeTankAfterRefill'][volume])
        self.assertEqual(e['welderNativeRefilled'],e['welderNativeFullRefusal']['tool'])
        self.assertEqual(e['welderNativeTankAfterRefill'],e['welderNativeFullRefusal']['tank'])

    def test_mop_proof_is_liquid_exchange_and_drain_contains_real_contamination(self):
        e=read('catalog-functions-verification.json')['evidence'];volume='Solution/Solution/Volume'
        def contents(v):return {r['ReagentId']:r['Quantity'] for r in v['Solution/Solution/Contents']}
        self.assertEqual(e['mopNativeActualBloodPuddle'],e['mopNativeDryRefusal']['puddle'])
        self.assertEqual(0,e['mopNativeDryRefusal']['mop'][volume])
        self.assertEqual({'Water':100},contents(e['mopNativeActuallyLoaded']))
        self.assertEqual(0,e['mopNativeLoadEmptyBucket'][volume])
        self.assertEqual({'Water':90,'Blood':10},contents(e['mopNativeBloodActuallyAbsorbed']))
        self.assertEqual({'Water':10},contents(e['mopNativePuddleAfterClean']))
        self.assertEqual(0,e['drainNativeMopActuallyEmpty'][volume])
        self.assertEqual({'Water':90,'Blood':10},contents(e['drainNativeActualBufferReceived']))
        self.assertEqual(0,e['drainNativeEmptyMopRefused']['mop'][volume])
        self.assertLess(e['drainNativeBufferActuallyDecays'][volume],e['drainNativeEmptyMopRefused']['drain'][volume])
        self.assertEqual(e['drainNativeStock']['settings'],e['drainNativeUntouchedSettingsAfter'])

    def test_lathe_cancel_refunds_pending_and_current_separately_on_stable_supply(self):
        e=read('catalog-functions-verification.json')['evidence'];mat='MaterialStorage/Storage[Steel]'
        self.assertEqual(3000,e['stableQueueBefore'][mat])
        self.assertEqual(1,e['stableQueueBefore']['Lathe/TimeMultiplier'])
        self.assertEqual(10,e['stableQueueSlowFixture']['Lathe/TimeMultiplier'])
        self.assertEqual(20,e['stableQueueActuallyReserved']['LatheProducing/ProductionLength'])
        self.assertEqual(2400,e['stableQueueActuallyReserved'][mat])
        self.assertEqual(1,sum(c['type']=='QueuedRecipeControl' for c in e['stableQueueActualQueuedUi']['controls']))
        self.assertEqual(2800,e['stableQueueBatchActuallyDeleted'][mat])
        self.assertEqual('CrowbarGreen',e['stableQueueBatchActuallyDeleted']['Lathe/CurrentRecipe'])
        self.assertFalse(any(c['type']=='QueuedRecipeControl' for c in e['stableQueueActualNoQueuedUi']['controls']))
        self.assertIsNone(e['stableQueueCurrentActuallyAborted']['Lathe/CurrentRecipe'])
        self.assertEqual(3000,e['stableQueueCurrentActuallyAborted'][mat])
        for key in ['stableQueueActuallyReserved','stableQueueBatchActuallyDeleted','stableQueueCurrentActuallyAborted']:
            self.assertTrue(e[key]['ApcPowerReceiver/Powered'])
        self.assertEqual([],e['stableQueueNoCancelledOutputs'])
        self.assertEqual(1,e['stableQueueTimeRestored']['Lathe/TimeMultiplier'])

    def test_gps_visibility_and_distress_use_actual_second_device_and_negative_control(self):
        e=read('catalog-functions-verification.json')['evidence']
        self.assertEqual('GM-SCOUT',e['gpsNativeScoutSavedName']['GPS/GpsName'])
        self.assertEqual('GM-RECEIVER',e['gpsNativeReceiverSavedName']['GPS/GpsName'])
        def peer(u):return any(c['type']=='GpsListEntry' and c.get('tooltip')=='GM-SCOUT' for c in u['controls'])
        self.assertTrue(peer(e['gpsNativePeerActualVisible']))
        self.assertFalse(peer(e['gpsNativePeerActuallyHiddenUi']))
        self.assertFalse(peer(e['gpsNativePeerStillHiddenUi']))
        self.assertTrue(peer(e['gpsNativePeerActuallyReappearedUi']))
        self.assertFalse(e['gpsNativeReceiverHiddenStillReceives']['GPS/Enabled'])
        self.assertFalse(e['gpsNativeReceiverStillHiddenAfterPeerOff']['GPS/Enabled'])
        self.assertTrue(e['gpsNativeScoutDistressOn']['GPS/InDistress'])
        self.assertFalse(e['gpsNativeScoutDistressOff']['GPS/InDistress'])
        self.assertEqual('red_exclamation',e['gpsNativeVisualReview']['distressIconObserved'])
        self.assertEqual('gps_device_glyph',e['gpsNativeVisualReview']['ordinaryIconObserved'])
        self.assertEqual(3,len({s['sha256'] for s in e['gpsNativeVisualReview']['images']}))

    def test_gps_tracking_uses_world_coordinates_and_native_clear(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertEqual(int(proof['owned']['nativeGpsScout']['net']),e['gpsNativeTrackedExactPeer']['GPS/TrackedEntity'])
        wrong=e['gpsOriginalLocalCoordinateGuardReconciled']['wrongParentLocalObservation']
        self.assertEqual((0,0),(wrong['x'],wrong['y']))
        own=e['gpsNativeOwnMapCoordinatesAfterRelocation'];target=e['gpsNativeScoutMapCoordinatesAfterRelocation']
        self.assertEqual((5.5,5.5),(own['x'],own['y']))
        self.assertEqual((5.5,7.5),(target['x'],target['y']))
        def label(key,name):return next(c['text'] for c in e[key]['controls'] if c.get('name')==name)
        self.assertEqual('6, 6',label('gpsNativeOwnActualLabelAfterRelocation','GpsPositionLabel'))
        self.assertEqual('6, 8',label('gpsNativeTrackedLabelAfterRelocation','TrackedPositionLabel'))
        self.assertIsNone(e['gpsNativeTrackingActuallyCleared']['GPS/TrackedEntity'])
        self.assertEqual('Н/Д',label('gpsNativeClearedLabel','TrackedPositionLabel'))
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['gpsNativeFinalOperatorHealth'])

    def test_tray_reveal_is_actual_client_state_and_range_has_enabled_control(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertFalse(e['trayHeldOffClientCable']['Sprite/Visible'])
        for key in ['trayNativeActualClientRevealed','trayRangeNearInitiallyRevealed','trayRangeBackInsideRevealed']:
            self.assertTrue(e[key]['client']['Sprite/Visible'])
            self.assertEqual('#FFFFFFCC',e[key]['client']['Sprite/Color'])
            self.assertIn('TrayRevealedComponent',e[key]['components'])
            self.assertTrue(e[key]['client']['SubFloorHide/IsUnderCover'])
        for key in ['trayNativeActualClientHiddenAgain','trayRangeOutsideActuallyHidden','trayRangeFinalCableHidden']:
            self.assertFalse(e[key]['client']['Sprite/Visible'])
            self.assertNotIn('TrayRevealedComponent',e[key]['components'])
        self.assertEqual(5.0,e['trayRangeActualOutsideDistance'])
        self.assertEqual({'TrayScanner/Enabled':True,'TrayScanner/Range':4},e['trayRangeStillEnabledOutside'])
        self.assertEqual('FloorSteel',e['trayNativeOnFloorUnchanged']['tiles'][0]['id'])
        self.assertEqual('Plating',e['trayOriginalFloorActuallyRestored']['tiles'][0]['id'])
        self.assertFalse(e['trayOriginalFloorActuallyRestored']['tiles'][0]['space'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['trayFinalActorHealth'])
        for key in ['nativeTrayCable','nativeTrayRcd','nativeTrayScanner']:self.assertTrue(proof['owned'][key]['deletedAfterTray'])

    def test_gas_analyzer_numbers_match_actual_ambient_and_closed_tank(self):
        e=read('catalog-functions-verification.json')['evidence'];actual=e['gasAnalyzerActualAmbientWorldMixture'];shown=e['gasAnalyzerActualAmbientParsed']
        self.assertEqual(actual['Volume'],shown['Volume'])
        self.assertAlmostEqual(actual['Pressure'],shown['Pressure'],delta=.03)
        self.assertAlmostEqual(actual['Temperature'],shown['Temperature'],delta=.15)
        tank=e['gasAnalyzerTankBeforeNativeScan'];shown=e['gasAnalyzerTankNativeParsedNumbers']
        self.assertEqual(tank['GasTank/Air/Volume'],shown['Volume'])
        self.assertEqual(tank['GasTank/Air/Pressure'],shown['Pressure'])
        self.assertAlmostEqual(tank['GasTank/Air/Temperature'],shown['Temperature'],delta=.15)
        gases=e['gasAnalyzerTankActualMoles'];self.assertEqual(gases['mapping']['slots'],len(gases['moles']))
        self.assertEqual(tank['GasTank/Air/TotalMoles'],gases['moles'][gases['mapping']['oxygenIndex']])
        self.assertEqual(1,sum(v>0 for v in gases['moles']))
        self.assertEqual(100,e['gasAnalyzerTankActualOxygenRow']['percent'])
        self.assertEqual(tank,e['gasAnalyzerTankAfterNativeScan'])
        self.assertEqual(tank,e['gasAnalyzerFinalTankUnchanged'])

    def test_gas_analyzer_range_falls_back_to_environment_and_requires_rescan(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence'];target=int(proof['owned']['nativeAnalyzerOxygenTank']['uid'])
        self.assertEqual(target,e['gasAnalyzerNativeExactTankTarget']['GasAnalyzer/Target'])
        self.assertEqual({'GasAnalyzer/Target':None,'GasAnalyzer/Enabled':True},e['gasAnalyzerNativeTargetDroppedOutside'])
        self.assertTrue(any(c['text']=='2500 л' for c in e['gasAnalyzerNativeAmbientFallbackUi']['labels']))
        self.assertIsNone(e['gasAnalyzerNoAutomaticReacquisition']['GasAnalyzer/Target'])
        self.assertEqual(target,e['gasAnalyzerNativeReacquiredSameTank']['GasAnalyzer/Target'])
        self.assertTrue(any(c['text']=='5 л' for c in e['gasAnalyzerReacquiredActualUi']['labels']))
        self.assertFalse(e['gasAnalyzerAfterNativeClose']['GasAnalyzer/Enabled'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['gasAnalyzerFinalActorHealth'])
        for key in ['nativeGasAnalyzer','nativeAnalyzerOxygenTank']:self.assertTrue(proof['owned'][key]['deletedAfterGasAnalyzer'])

    def test_forensic_scan_and_report_contain_real_native_fingerprint(self):
        e=read('catalog-functions-verification.json')['evidence']
        self.assertIsNone(e['forensicPaperBeforeTouch']['Forensics/Fingerprints'])
        self.assertEqual([],e['forensicOriginalGloveContainers']['gloves'])
        prints=e['forensicPaperAfterNativeTouch']['Forensics/Fingerprints']
        self.assertTrue(prints)
        scan=e['forensicNativeActualScanResult']
        self.assertEqual(prints,scan['ForensicScanner/Fingerprints'])
        self.assertEqual('бумага',scan['ForensicScanner/LastScannedName'])
        self.assertGreater(scan['ForensicScanner/ScanTime'],0)
        report=e['forensicNativeActualReportContent']['Paper/Content']
        self.assertTrue(all(p in report for p in prints))
        control=e['forensicNativeCooldownNoExtraReport']
        self.assertEqual('native_ui_disabled',control['control']['kind'])
        self.assertFalse(control['control']['clickedAgain'])
        self.assertLess(control['control']['elapsedSeconds'],e['forensicScannerOriginalFields']['ForensicScanner/PrintCooldown'])
        self.assertEqual(1,len(control['reports']))
        self.assertEqual('ForensicReportPaper',control['reports'][0]['prototype'])

    def test_forensic_clear_preserves_original_clue_and_printed_report(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        before=e['forensicNativeBeforeClear'];after=e['forensicNativeActuallyCleared']
        self.assertTrue(before['ForensicScanner/Fingerprints'])
        for field in ['Fingerprints','Fibers','TouchDNAs','SolutionDNAs']:
            self.assertEqual([],after['ForensicScanner/'+field])
        self.assertEqual('',after['ForensicScanner/LastScannedName'])
        self.assertEqual(before['ForensicScanner/ScanTime'],after['ForensicScanner/ScanTime'])
        self.assertEqual([],before['ForensicScanner/Residues'])
        self.assertEqual([],after['ForensicScanner/Residues'])
        self.assertEqual(e['forensicPaperAfterNativeTouch']['Forensics/Fingerprints'],e['forensicNativeOriginalClueAfterClear']['Forensics/Fingerprints'])
        self.assertEqual(e['forensicNativeActualReportContent'],e['forensicNativeReportPreservedAfterClear'])
        buttons=[c for c in e['forensicNativeActualClearedUi']['controls'] if c.get('name') in ['Print','Clear'] and c['type']=='Button']
        self.assertEqual(2,len(buttons));self.assertTrue(all(c['disabled'] for c in buttons))
        for key in ['nativeForensicScanner','nativeForensicPaper','nativeForensicReport']:
            self.assertTrue(proof['owned'][key]['deletedAfterForensic'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['forensicNativeFinalHealth'])

    def test_pad_real_examine_matches_actor_and_reuse_does_not_overwrite(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        original=e['forensicPadActorFingerprint']['Fingerprint/Fingerprint']
        other=e['forensicPadOtherDonorFingerprint']['Fingerprint/Fingerprint']
        self.assertNotEqual(original,other)
        for field in ['forensicPadActualFilledExamine','forensicPadActualReuseExamine']:
            text='\n'.join(c.get('text') or '' for c in e[field]['controls'])
            self.assertIn('содержит образец: '+original,text)
            self.assertNotIn(other,text)
        text='\n'.join(c.get('text') or '' for c in e['forensicEmptyPadActuallyUnusedExamine']['controls'])
        self.assertIn('Она ещё не использовалась',text)
        self.assertEqual(e['forensicPadVisualCompareBeforeScanner'],e['forensicPadVisualComparisonScannerPreserved'])
        visual=e['forensicPadVisualReview']
        self.assertEqual('Найдены совпадения по отпечаткам пальцев!',visual['positiveObserved'])
        self.assertEqual('Совпадений не найдено!',visual['negativeObserved'])
        import hashlib
        root=HERE.parents[2]
        self.assertEqual(2,len(visual['images']))
        for pin in visual['images']:
            self.assertEqual(pin['sha256'],hashlib.sha256((root/pin['path']).read_bytes()).hexdigest())

    def test_soap_removes_real_prints_and_clear_retains_positive_residue(self):
        e=read('catalog-functions-verification.json')['evidence']
        self.assertTrue(e['forensicSoapClueBefore']['Forensics/Fingerprints'])
        self.assertEqual([],e['forensicSoapClueBefore']['Forensics/Residues'])
        self.assertEqual(12,e['forensicSoapStock']['CleansForensics/CleanDelay'])
        self.assertIn('ForensicsComponent',e['forensicSoapAfterPickupActualComponents'])
        cleaned=e['forensicSoapActualCleanedClue'];self.assertEqual([],cleaned['Forensics/Fingerprints'])
        self.assertEqual(['липкие зелёные остатки'],cleaned['Forensics/Residues'])
        scan=e['forensicSoapResidueActuallyScanned'];clear=e['forensicSoapResidueActualClear']
        self.assertEqual(cleaned['Forensics/Residues'],scan['ForensicScanner/Residues'])
        self.assertEqual(scan['ForensicScanner/Residues'],clear['ForensicScanner/Residues'])
        self.assertEqual(scan['ForensicScanner/ScanTime'],clear['ForensicScanner/ScanTime'])
        self.assertEqual('',clear['ForensicScanner/LastScannedName'])
        self.assertEqual(cleaned['Forensics/Residues'],e['forensicSoapClueAfterRescanClear']['Forensics/Residues'])

    def test_evidence_bag_native_lifecycle_preserves_and_returns_exact_original(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        own=proof['owned'];net=own['forensicClueCrowbar']['net']
        self.assertFalse(e['evidenceBagStock']['fields']['Lock/Locked'])
        self.assertEqual([],e['evidenceBagStock']['entity']['containers']['slot'])
        sealed=e['evidenceBagActuallySealed'];self.assertTrue(sealed['fields']['Lock/Locked'])
        self.assertEqual([net],sealed['entity']['containers']['slot'])
        clue=e['evidenceBagClueAfterActualPickup'];self.assertEqual(clue,e['evidenceBagOriginalCluePreservedAfterSeal'])
        scan=e['evidenceBagActualContentsScan'];self.assertEqual('монтировка',scan['ForensicScanner/LastScannedName'])
        self.assertEqual(clue['Forensics/Fingerprints'],scan['ForensicScanner/Fingerprints'])
        self.assertEqual(clue['Forensics/Residues'],scan['ForensicScanner/Residues'])
        self.assertIsNone(e['evidenceBagNativeUnsealDestroyedBag']['MetaData/NetEntity'])
        self.assertTrue(own['forensicActualBag']['destroyedAfterNativeUnseal'])
        self.assertEqual(e['evidenceBagClueBeforeUnseal'],e['evidenceBagNativeUnsealPreservedClue'])
        self.assertEqual([net],e['evidenceBagExactRecoveredInHand'])
        for key in ['nativeForensicPad','nativeForensicSecondDonor','forensicSecondScanner','forensicClueCrowbar','forensicEmptyPad','forensicTraceSoap']:
            self.assertTrue(own[key]['deletedAfterForensicFollowup'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['forensicFollowupFinalHealth'])

    def test_suit_sensors_native_modes_and_wearer_lifecycle_do_not_imply_station_delivery(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertIsNone(e['suitSensorStock']['SuitSensor/User'])
        self.assertIsNone(e['suitSensorHeldUserBeforeWear']['SuitSensor/User'])
        self.assertEqual(int(proof['owned']['clinicalOperator']['uid']),e['suitSensorActualWearer']['SuitSensor/User'])
        sequence=e['suitSensorActualModeSequence']
        self.assertEqual(['SensorOff','SensorBinary','SensorVitals','SensorCords','SensorOff'],[r['mode'] for r in sequence])
        for row in sequence:
            self.assertEqual(row['mode'],row['fields']['SuitSensor/Mode'])
            text='\n'.join(c.get('text') or '' for c in row['ui']['controls'])
            self.assertIn('датчики',text)
        self.assertEqual(e['suitSensorStock']['SuitSensor/Mode'],e['suitSensorRestoredOriginalMode']['SuitSensor/Mode'])
        self.assertIsNone(e['suitSensorNativeRemovedUser']['SuitSensor/User'])
        self.assertEqual({'SuitSensor/StationId':None,'SuitSensor/ConnectedServer':None},e['suitSensorObservedStationScope'])
        self.assertTrue(proof['owned']['nativeSensorUniform']['deletedAfterSensor'])

    def test_real_emp_consumes_grenade_then_naturally_restores_distinct_sensor_locks(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertEqual(60,e['empGrenadeStock']['EmpOnTrigger/DisableDuration'])
        self.assertEqual({'EmpOnTrigger/Range':1.5,'EmpOnTrigger/DisableDuration':8},e['empGrenadeActualConfigured'])
        for key,locked in [('nativeEmpNormalSuit',False),('nativeEmpLockedSuit',True)]:
            self.assertNotIn('EmpDisabledComponent',e['empSensorBeforeActualPulse'][key]['components'])
            disabled=e['empSensorActuallyDisabled'][key]
            self.assertIn('EmpDisabledComponent',disabled['components'])
            self.assertEqual('SensorOff',disabled['fields']['SuitSensor/Mode'])
            self.assertTrue(disabled['fields']['SuitSensor/ControlsLocked'])
            self.assertEqual('SensorCords',disabled['fields']['SuitSensor/PreviousMode'])
            self.assertEqual(locked,disabled['fields']['SuitSensor/PreviousControlsLocked'])
            restored=e['empSensorActuallyRestored'][key]
            self.assertNotIn('EmpDisabledComponent',restored['components'])
            self.assertEqual('SensorCords',restored['fields']['SuitSensor/Mode'])
            self.assertEqual(locked,restored['fields']['SuitSensor/ControlsLocked'])
            self.assertTrue(proof['owned'][key]['deletedAfterEmp'])
        self.assertIsNone(e['empGrenadeActuallyConsumed']['MetaData/NetEntity'])
        self.assertTrue(proof['owned']['nativeEmpGrenade']['consumedByNativeEmp'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['empSensorFinalHealth'])

    def test_native_gloves_block_sample_leave_real_fibers_and_bare_control_adds_print(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertIn('FingerprintMaskComponent',e['forensicMaskGloveStock']['components'])
        self.assertEqual([proof['owned']['nativeForensicMaskGloves']['net']],e['forensicMaskGlovesActuallyEquipped']['containers']['gloves'])
        self.assertIsNone(e['forensicMaskBlockedPadLabel']['Label/CurrentLabel'])
        blocked='\n'.join(c.get('text') or '' for c in e['forensicMaskActuallyBlockedPadExamine']['controls'])
        self.assertIn('Она ещё не использовалась',blocked)
        original=e['forensicPadActorFingerprint']['Fingerprint/Fingerprint']
        successful='\n'.join(c.get('text') or '' for c in e['forensicMaskSamePadActualBareSampleExamine']['controls'])
        self.assertIn('содержит образец: '+original,successful)
        gloved=e['forensicMaskActualGlovedTouch'];bare=e['forensicMaskActualBareTouchPreservedFibers']
        self.assertEqual([],gloved['Forensics/Fingerprints']);self.assertTrue(gloved['Forensics/Fibers'])
        self.assertEqual([original],bare['Forensics/Fingerprints']);self.assertEqual(gloved['Forensics/Fibers'],bare['Forensics/Fibers'])
        cleaned=e['forensicMaskRealFibersAndPrintsCleaned'];self.assertEqual([],cleaned['Forensics/Fingerprints']);self.assertEqual([],cleaned['Forensics/Fibers']);self.assertTrue(cleaned['Forensics/Residues'])
        for key in ['nativeForensicMaskGloves','nativeForensicMaskPad','nativeForensicMaskPaper','nativeForensicMaskSoap']:
            self.assertTrue(proof['owned'][key]['deletedAfterGloveForensic'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['forensicMaskFinalHealth'])

    def test_paper_label_uses_separate_slot_and_returns_same_physical_sheet(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence'];sheet=proof['owned']['nativePaperLabelSheet']['net']
        self.assertEqual([],e['paperLabelBagOriginal']['entity']['containers']['paper_label'])
        routed=e['paperLabelActualUseRouted']['containers'];self.assertEqual([sheet],routed['paper_label']);self.assertEqual([],routed['slot'])
        self.assertFalse(e['paperLabelBagStillUnlocked']['Lock/Locked'])
        content=e['paperLabelFixtureContentConfirmed']['Paper/Content']
        text='\n'.join(c.get('text') or '' for c in e['paperLabelNativeActualReadExamine']['controls']);self.assertIn(content,text);self.assertIn('Прикреплена этикетка',text)
        self.assertEqual([sheet],e['paperLabelExactReturnedSheetInHand'])
        self.assertEqual(content,e['paperLabelReturnedContentUnchanged']['Paper/Content'])
        text='\n'.join(c.get('text') or '' for c in e['paperLabelNativeActualRemovedExamine']['controls']);self.assertNotIn(content,text)
        for key in ['nativePaperLabelBag','nativePaperLabelSheet']:self.assertTrue(proof['owned'][key]['deletedAfterPaperLabel'])

    def test_real_blood_has_retained_trace_distinct_from_current_solution_dna(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence'];dna=e['forensicDnaActualDonor']['Dna/DNA']
        drawn=e['forensicDnaActualBloodDrawn'];self.assertEqual(5,drawn['Solution/Solution/Volume'])
        blood=next(x for x in drawn['Solution/Solution/Contents'] if x['ReagentId']=='Blood');self.assertEqual('!type:DnaData',blood['data'][0]['$yamlTag']);self.assertEqual(dna,blood['data'][0]['$value']['dNA'])
        self.assertEqual(0,e['forensicDnaActualBeakerEmptyAfterSpill']['Solution/Solution/Volume'])
        self.assertEqual([[dna,0]],e['forensicDnaBeakerRetainedTraceWhenEmpty']['Forensics/DNAs'])
        empty=e['forensicDnaActualEmptyBeakerScan'];self.assertEqual([[dna,0]],empty['ForensicScanner/TouchDNAs']);self.assertEqual([],empty['ForensicScanner/SolutionDNAs'])
        self.assertEqual(5,e['forensicDnaActualPuddleContents']['Solution/Solution/Volume'])
        self.assertIn('DNASolutionScannable',e['forensicDnaActualPuddleTag']['Tag/Tags'])
        puddle=e['forensicDnaActualPuddleSolutionScan'];self.assertEqual([],puddle['ForensicScanner/TouchDNAs']);self.assertEqual([[dna,0]],puddle['ForensicScanner/SolutionDNAs'])
        self.assertIn(dna,e['forensicDnaActualReport']['Paper/Content'])
        for key in ['forensicDnaActualEmptyBeakerUi','forensicDnaActualPuddleUi']:
            self.assertIn(dna,'\n'.join(c.get('text') or '' for c in e[key]['controls']))
        age=e['forensicDnaObservedAgeControl'];self.assertEqual(0,age['actualTransferredDnaDataFreshness']);self.assertEqual(34,age['reportedMinutesAgo']);self.assertGreater(age['elapsedWallSeconds'],0);self.assertLess(age['elapsedWallSeconds'],age['reportedMinutesAgo']*60)
        for key in ['forensicDnaReport','forensicDnaScanner','forensicDnaSyringe','forensicDnaBeaker','forensicDnaRealPuddle','forensicDnaDonor']:self.assertTrue(proof['owned'][key]['deletedAfterDnaForensic'])
        for name in ['forensic_native_real_donor_blood_transfer_and_native_spill','forensic_native_dna_empty_trace_solution_scan_and_print_cleanup']:
            self.assertFalse(any(row['op'].startswith('vv.write') for row in proof['cases'][name]['receipts']))
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['forensicDnaDonorFinalHealth'])
        self.assertEqual(e['forensicDnaDonorFinalHealth'],e['forensicDnaFinalObserverHealth'])

    def test_all_initial_bedsheets_have_real_native_outputs_including_white_exception(self):
        proof=read('catalog-functions-verification.json');matrix=proof['evidence']['bedsheetCutMatrix'];queue=read('catalog-function-queue.json');root=HERE.parents[2]
        self.assertEqual(queue['inventory']['sha256'],matrix['inventorySha256'])
        inventory=json.loads((root/matrix['inventoryPath']).read_text(encoding='utf8'))
        expected={r['id'] for r in inventory['items'] if r['id'].startswith('Bedsheet')}
        self.assertEqual(30,matrix['candidateCount']);self.assertEqual(expected,set(matrix['candidateIds']));self.assertEqual(expected,{row['id'] for row in matrix['rows']});self.assertEqual(30,len(matrix['rows']))
        for row in matrix['rows']:
            with self.subTest(item=row['id']):
                white=row['id']=='BedsheetWhite';proto='ClothingOuterGhostSheet' if white else 'MaterialCloth1';count=1 if white else 3
                self.assertEqual('passed',row['status']);self.assertEqual(proto,row['expectedPrototype']);self.assertEqual(count,row['actualUnits']);self.assertEqual(count,sum(o['count'] for o in row['actualOutputs']))
                self.assertTrue(all(o['entity']['prototype']==proto for o in row['actualOutputs']));self.assertTrue(row['outputsCleaned']);self.assertIsNone(row['targetDeleted']['MetaData/NetEntity'])
                self.assertEqual('Knife',row['stock']['Butcherable/Type']);self.assertEqual(1,row['stock']['Butcherable/ButcherDelay'])
                for o in row['actualOutputs']:
                    fixture=proof['owned'][o['key']];self.assertTrue(fixture.get('deletedAfterSharp') or fixture.get('deletedAfterSheetMatrix'))
        cases=read('catalog-functions-cases.json')['cases'];pairs={(r['id'],r['scenario']) for r in cases}
        self.assertTrue(all((row['id'],row['recipeId']) in pairs for row in matrix['rows']))

    def test_sharp_use_and_native_verb_do_not_replace_output_with_field_writes(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence'];self.assertFalse(e['sharpNativeOriginalCombat']['CombatMode/IsInCombatMode'])
        self.assertEqual(1,e['sharpNativeKnifeStock']['Sharp/ButcherDelayModifier'])
        self.assertEqual({'Use','verb'},{row['route'] for row in e['sharpNativeActualYieldRows']})
        self.assertIn('InteractionVerb: Разделать',e['sharpNativeBlueActualVerbs'])
        self.assertTrue(all(row['totalClothUnits']==3 for row in e['sharpNativeActualYieldRows']))
        for name in ['sharp_native_bedsheet_use_and_verb_actual_cloth_yields','bedsheet_all30_native_cut_matrix_and_white_ghost_costume']:
            self.assertEqual('passed',proof['cases'][name]['status']);self.assertFalse(any(row['op'].startswith('vv.write') for row in proof['cases'][name]['receipts']))
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['bedsheetMatrixFinalHealth'])

    def test_native_floor_placement_consumes_input_and_pry_returns_new_item(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence'];own=proof['owned']
        for key,expected in [('floorTileNativeOriginalCell','Plating'),('floorTileNativeActuallyPlaced','FloorSteel'),('floorTileNativeActuallyPriedAndRestored','Plating')]:
            tile=e[key]['tiles'][0];self.assertEqual((6,7),(tile['x'],tile['y']));self.assertEqual(expected,tile['id']);self.assertFalse(tile['space'])
        self.assertEqual(1,e['floorTileNativeStock']['Stack/Count']);self.assertFalse(e['floorTileNativeStock']['Stack/Unlimited']);self.assertIsNone(e['floorTileNativeStackActuallyConsumed']['MetaData/NetEntity'])
        self.assertTrue(own['nativeFloorSteelTile']['consumedByNativeFloorPlacement'])
        returned=e['floorTileNativeActuallyReturnedItem'];self.assertEqual('FloorTileItemSteel',returned['entity']['prototype']);self.assertEqual(1,returned['fields']['Stack/Count']);self.assertEqual(e['floorTileNativeStock']['FloorTile/Outputs'],returned['fields']['FloorTile/Outputs'])
        self.assertNotEqual(own['nativeFloorSteelTile']['net'],returned['entity']['entity'])
        self.assertIn('Prying',e['floorTileCrowbarStock']['Tool/Qualities']);self.assertTrue(e['floorTileCrowbarStock']['ToolTileCompatible/RequiresUnobstructed'])
        self.assertFalse(any(r['op'].startswith('vv.write') for r in proof['cases']['floor_tile_native_stack_place_and_crowbar_pry_same_cell_restore']['receipts']))
        for key in ['nativeFloorCrowbar','nativeFloorReturnedTile']:self.assertTrue(own[key]['deletedAfterFloorTile'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['floorTileNativeFinalHealth'])

    def test_all_ten_native_carpet_rolls_create_entity_then_cut_to_cloth_without_changing_grid(self):
        proof=read('catalog-functions-verification.json');m=proof['evidence']['carpetNativeMatrix'];root=HERE.parents[2];inventory=json.loads((root/m['inventoryPath']).read_text(encoding='utf8'))
        ids={r['id'] for r in inventory['items'] if r['id'].startswith('FloorCarpetItem')}
        self.assertEqual(10,m['candidateCount']);self.assertEqual(10,len(m['rows']));self.assertEqual(ids,set(m['candidateIds']));self.assertEqual(ids,{r['id'] for r in m['rows']});self.assertEqual(read('catalog-function-queue.json')['inventory']['sha256'],m['inventorySha256'])
        pairs={(r['id'],r['scenario']) for r in read('catalog-functions-cases.json')['cases']}
        for row in m['rows']:
            with self.subTest(item=row['id']):
                self.assertEqual('passed',row['status']);self.assertEqual(['Plating'],row['stock']['FloorTile/Outputs']);self.assertEqual(1,row['stock']['Stack/Count']);self.assertEqual(row['carpetPrototype'],row['stock']['SpawnAfterInteract/Prototype']);self.assertEqual(.5,row['stock']['SpawnAfterInteract/DoAfterTime']);self.assertIsNone(row['inputConsumed']['MetaData/NetEntity'])
                self.assertEqual(row['carpetPrototype'],row['actualCarpetEntity']['prototype']);self.assertEqual(2,row['butcherStock']['Butcherable/ButcherDelay']);self.assertIsNone(row['carpetConsumed']['MetaData/NetEntity']);self.assertEqual('MaterialCloth1',row['actualCloth']['prototype']);self.assertEqual(1,row['clothCount']);self.assertEqual([],row['extraReturnedRolls'])
                for key in ['afterPlace','afterCut']:self.assertEqual('Plating',row[key]['tiles'][0]['id']);self.assertFalse(row[key]['tiles'][0]['space'])
                self.assertTrue(proof['owned'][row['clothKey']]['deletedAfterCarpetMatrix']);self.assertTrue(row['outputsCleaned']);self.assertIn((row['id'],'item.carpet.native.place'),pairs);self.assertIn((row['carpetPrototype'],'item.carpet.native.cut'),pairs)
        case=proof['cases']['carpet_all10_native_roll_place_and_sharp_cut_matrix'];self.assertEqual('passed',case['status']);self.assertFalse(any(r['op'].startswith('vv.write') for r in case['receipts']));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},proof['evidence']['carpetMatrixFinalHealth'])

    def test_geiger_real_signal_has_zero_control_and_independent_receiver(self):
        e=read('catalog-functions-verification.json')['evidence']
        self.assertFalse(e['geigerNativeStock']['Geiger/AttachedToSuit'])
        self.assertFalse(e['geigerNativeStock']['Geiger/IsEnabled'])
        self.assertTrue(e['geigerNativeHeldActuallyOn']['Geiger/IsEnabled'])
        signal=e['geigerActualStockSourceSignal']
        self.assertEqual(.16,signal['Geiger/CurrentRadiation'])
        self.assertEqual(signal['Geiger/CurrentRadiation'],signal['RadiationReceiver/CurrentRadiation'])
        self.assertEqual('None',signal['Geiger/DangerLevel'])
        self.assertIsNone(signal['Geiger/User'])
        zero=e['geigerActualZeroAfterSourceDeleted'];self.assertTrue(zero['Geiger/IsEnabled'])
        self.assertEqual(0,zero['Geiger/CurrentRadiation'])
        self.assertEqual(0,zero['RadiationReceiver/CurrentRadiation'])
        self.assertFalse(e['geigerNativeFinalOff']['Geiger/IsEnabled'])
        self.assertIsNone(e['geigerNativeFinalOff']['RadiationReceiver/CurrentRadiation'])
        self.assertTrue(e['geigerNativeHeldZeroUi']['labels'])
        self.assertTrue(e['geigerNativeFinalDisabledUi']['labels'])

    def test_source_component_edits_change_actual_radiation_and_controls_restore(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertEqual({'RadiationSource/Enabled':True,'RadiationSource/Intensity':.08,'Stack/Count':1},e['geigerActualSourceStock'])
        self.assertEqual(.16,e['geigerSourceIntensityActuallyChanged']['RadiationSource/Intensity'])
        self.assertEqual(.32,e['geigerActualHigherSignal']['Geiger/CurrentRadiation'])
        self.assertEqual('Low',e['geigerActualHigherSignal']['Geiger/DangerLevel'])
        self.assertFalse(e['geigerSourceActuallyDisabled']['RadiationSource/Enabled'])
        self.assertTrue(e['geigerActualZeroWhileSourceDisabled']['Geiger/IsEnabled'])
        self.assertEqual(0,e['geigerActualZeroWhileSourceDisabled']['Geiger/CurrentRadiation'])
        self.assertTrue(e['geigerSourceActuallyReenabled']['RadiationSource/Enabled'])
        self.assertEqual(.32,e['geigerActualSignalReturned']['Geiger/CurrentRadiation'])
        self.assertEqual(.08,e['geigerSourceIntensityRestored']['RadiationSource/Intensity'])
        self.assertEqual(.16,e['geigerActualStockSignalRestored']['Geiger/CurrentRadiation'])
        self.assertEqual(.06,e['geigerObserverHealthAfterSource']['Damageable/TotalDamage'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['geigerObserverKnownNativeRejuvenation'])
        self.assertEqual(e['geigerObserverKnownNativeRejuvenation'],e['geigerFinalObserverHealth'])
        for key in ['nativeGeigerCounter','nativeGeigerSource']:self.assertTrue(proof['owned'][key]['deletedAfterGeiger'])

    def test_melee_proof_uses_native_combat_and_actual_controlled_damage(self):
        proof = read('catalog-functions-verification.json'); e = proof['evidence']
        self.assertFalse(e['combatModeBeforeAction']['CombatMode/IsInCombatMode'])
        self.assertTrue(e['combatModeNativeOn']['CombatMode/IsInCombatMode'])
        self.assertFalse(e['combatModeNativeOff']['CombatMode/IsInCombatMode'])
        for key in ['meleeSingleBefore', 'meleeDoubleBefore']:
            self.assertEqual(0, e[key]['Damageable/TotalDamage'])
        self.assertEqual(10, e['meleeSingleAfter']['Damageable/Damage/DamageDict[Blunt]'])
        self.assertEqual(15, e['meleeDoubleAfter']['Damageable/Damage/DamageDict[Blunt]'])
        self.assertEqual(10, e['meleeSingleChestAfter']['Damageable/Damage/DamageDict[Blunt]'])
        self.assertEqual(15, e['meleeDoubleChestAfter']['Damageable/Damage/DamageDict[Blunt]'])
        self.assertTrue(e['meleeDoubleWielded']['Wieldable/Wielded'])
        self.assertFalse(e['meleeFinalActor']['CombatMode/IsInCombatMode'])
        self.assertTrue(e['meleeFinalActor']['Eye/DrawLight'])
        self.assertTrue(e['meleeFinalActor']['Eye/DrawFov'])
        self.assertEqual('#000000FF', e['meleeAmbientRestored']['MapLight/AmbientLightColor'])
        for key in ['meleeSingleTarget','meleeDoubleTarget','meleeDamageBat']:
            self.assertTrue(proof['owned'][key]['deletedAfterMelee'])

    def test_vending_proves_real_output_stock_package_gates_and_hidden_restore(self):
        e = read('catalog-functions-verification.json')['evidence']
        field = 'VendingMachine/Inventory[DrinkColaCan]/Amount'
        self.assertEqual(1,e['vendingColaBefore'][field]-e['vendingColaAfter'][field])
        self.assertEqual('DrinkColaCan',e['vendingActualColaOutput']['prototype'])
        self.assertEqual(e['vendingBeforeClosedPanel'],e['vendingClosedPanelRefused']['machine'])
        self.assertEqual('VendingMachineRestockRobustSoftdrinks',e['vendingClosedPanelRefused']['box'])
        self.assertTrue(e['vendingPanelNativeOpened']['WiresPanel/Open'])
        self.assertFalse(e['vendingPanelNativeClosed']['WiresPanel/Open'])
        before = e['vendingBeforeClosedPanel']['VendingMachine/Inventory']
        after = e['vendingNativeRestocked']['VendingMachine/Inventory']
        self.assertEqual(8,len(before))
        for key in before:
            self.assertEqual(3,after[key]['amount']-before[key]['amount'])
        self.assertIsNone(e['vendingRestockPackageConsumed']['MetaData/NetEntity'])
        self.assertTrue(e['vendingBeforeWrongKit']['WiresPanel/Open'])
        self.assertEqual(e['vendingBeforeWrongKit'],e['vendingWrongKitRefused']['machine'])
        self.assertEqual('VendingMachineRestockChefvend',e['vendingWrongKitRefused']['box'])
        for name,count in [('vendingContrabandHiddenUi',8),('vendingContrabandActualUi',10),('vendingHiddenRestoredUi',8)]:
            self.assertEqual(count,sum(c['type']=='VendingMachineGridSlot' for c in e[name]['controls']))
        field = 'VendingMachine/ContrabandInventory[DrinkColaBottleFull]/Amount'
        self.assertEqual(1,e['vendingHiddenBottleBefore'][field]-e['vendingHiddenBottleAfter'][field])
        self.assertEqual('DrinkColaBottleFull',e['vendingHiddenBottleActualOutput']['prototype'])
        self.assertFalse(e['vendingContrabandRestored']['VendingMachine/Contraband'])

    def test_storage_uses_actual_server_location_native_keys_and_real_collected_ids(self):
        proof = read('catalog-functions-verification.json'); e = proof['evidence']
        self.assertEqual([0,0],e['rearrangeActualServerBefore']['position'])
        self.assertEqual([4,1],e['rearrangeActualServerAfter']['position'])
        self.assertEqual('South',e['rearrangeActualServerAfter']['direction'])
        self.assertEqual([2,2],e['rearrangeActualRotatedServer']['position'])
        self.assertEqual('East',e['rearrangeActualRotatedServer']['direction'])
        self.assertEqual(e['rearrangeActualRotatedServer']['soleItemNet'],e['rearrangeSavedReinsertActual']['soleItemNet'])
        self.assertEqual([2,2],e['rearrangeSavedReinsertActual']['position'])
        self.assertEqual('East',e['rearrangeSavedReinsertActual']['direction'])
        self.assertTrue(e['rearrangeNativeSavedLocation']['Storage/SavedLocations'])
        self.assertTrue(all(not v for v in e['rearrangeNativeUnmarked']['Storage/SavedLocations'].values()))
        self.assertEqual([],e['rearrangeEmptyHandForExtract']['contents'])
        self.assertEqual(e['trashQuickSingleInserted'],e['trashCrowbarRefused']['bagContents'])
        expected = {proof['owned'][k]['net'] for k in ['trashQuickPaper','trashAreaPaper','trashAreaWrapper']}
        self.assertEqual(expected,set(e['trashAreaActuallyCollected']))
        self.assertNotIn(proof['owned']['trashRejectedCrowbar']['net'],e['trashAreaActuallyCollected'])
        self.assertEqual([],e['trashDumpActuallyEmpty'])
        self.assertEqual(expected,{v['entity'] for v in e['trashDumpExactFloorItems'].values()})
        self.assertTrue(all(v['parent']==proof['grid'] for v in e['trashDumpExactFloorItems'].values()))

    def test_wire_trials_keep_live_mapping_native_tools_effect_and_power_caveat(self):
        p = read('catalog-functions-verification.json'); e = p['evidence']
        mapping=e['wireStableActualMapping']
        self.assertEqual('Vending',mapping['Wires/LayoutId'])
        self.assertEqual(4,mapping['Wires/WiresList[6]/OriginalPosition'])
        self.assertEqual(mapping,e['wireCutMendCurrentMapping'])
        self.assertIn('Pulsing',e['wireMultitoolQualities']['Tool/Qualities'])
        self.assertIn('Cutting',e['wireCuttersActualQualities']['Tool/Qualities'])
        self.assertFalse(e['wireMultitoolCutRefused']['VendingMachine/Contraband'])
        self.assertTrue(e['wireStablePulseOn']['VendingMachine/Contraband'])
        self.assertTrue(all(v['state']['ApcPowerReceiver/Powered'] for v in e['wireStablePulseSamples']))
        self.assertFalse(e['wireStablePulseSamples'][-1]['state']['VendingMachine/Contraband'])
        self.assertGreaterEqual(e['wireStablePulseElapsedSeconds'],29)
        self.assertLessEqual(e['wireStablePulseElapsedSeconds'],36)
        self.assertTrue(e['wireStableSupplyRefillsSeconds'])
        self.assertEqual({'ApcPowerReceiver/Powered':False,'VendingMachine/Contraband':False},e['wirePulseFinalPower'])
        self.assertEqual('reconciled',p['cases']['wires_multitool_native_contacts_pulse_and_auto_restore']['status'])
        self.assertTrue(e['wireNativeCutEffect']['VendingMachine/Contraband'])
        self.assertFalse(e['wireNativeMendEffect']['VendingMachine/Contraband'])
        self.assertEqual({'WiresPanel/Open':False,'VendingMachine/Contraband':False},e['wireFinalRestoredPanel'])

    def test_rcd_floor_route_has_real_tiles_charges_partial_cartridge_and_restoration(self):
        p=read('catalog-functions-verification.json');e=p['evidence']
        self.assertEqual('Plating',e['rcdFloorOriginalTile']['tiles'][0]['id'])
        self.assertEqual('FloorSteel',e['rcdFloorActuallyBuilt']['tiles'][0]['id'])
        self.assertFalse(e['rcdFloorActuallyBuilt']['tiles'][0]['space'])
        self.assertEqual(45,e['rcdFloorInitialCharges']['LimitedCharges/LastCharges'])
        self.assertEqual(44,e['rcdFloorChargesSpent']['LimitedCharges/LastCharges'])
        self.assertEqual(45,e['rcdFloorNativeRefilled']['LimitedCharges/LastCharges'])
        self.assertEqual(30,e['rcdFloorAmmoInitial']['RCDAmmo/Charges'])
        self.assertEqual(29,e['rcdFloorAmmoAfterRefill']['RCDAmmo/Charges'])
        self.assertEqual(e['rcdFloorNativeRefilled'],e['rcdFloorFullRefillRefused']['tool'])
        self.assertEqual(e['rcdFloorAmmoAfterRefill'],e['rcdFloorFullRefillRefused']['ammo'])
        self.assertEqual('Plating',e['rcdFloorActuallyRestored']['tiles'][0]['id'])
        self.assertFalse(e['rcdFloorActuallyRestored']['tiles'][0]['space'])
        self.assertEqual(e['rcdFloorInitialCharges']['LimitedCharges/MaxCharges'],e['rcdFloorFinalCharges']['LimitedCharges/LastCharges'])
        self.assertTrue(p['owned']['floorRcd']['deletedAfterFloorTest'])
        self.assertTrue(p['owned']['floorRcdAmmo']['deletedAfterFloorTest'])

    def test_chemmaster_actual_doses_labels_original_receipt_and_conserved_stock(self):
        p=read('catalog-functions-verification.json');e=p['evidence']
        self.assertEqual(15,e['chemMasterTransferredToBuffer']['buffer']['Solution/Solution/Volume'])
        self.assertEqual(5,e['chemMasterTransferredBackToBeaker']['beaker']['Solution/Solution/Volume'])
        self.assertEqual(10,e['chemMasterTransferredBackToBeaker']['buffer']['Solution/Solution/Volume'])
        self.assertEqual(3,len(e['chemMasterActualThreePills']))
        self.assertEqual(3,len(set(e['chemMasterActualThreePillIds'])))
        for pill in e['chemMasterActualThreePills']:
            self.assertEqual('Pill',pill['entity']['prototype'])
            self.assertEqual('GM Water 5',pill['fields']['Label/CurrentLabel'])
            self.assertEqual(5,pill['solution']['Solution/Solution/Volume'])
            self.assertEqual({'Water':5},{r['ReagentId']:r['Quantity'] for r in pill['solution']['Solution/Solution/Contents']})
            self.assertEqual([],pill['solution']['Solution/Solution/Contents'][0]['data'])
        # Native UI dispatch receipt is distinct from the MCP wrapper state;
        # the three real output solutions above provide effect verification.
        self.assertEqual('dispatched',e['chemMasterOriginalCreateReceipt']['status'])
        self.assertEqual('reconciled',p['cases']['chemmaster_native_print_three_five_unit_labelled_pills']['status'])
        self.assertEqual(e['chemMasterActualThreePillIds'],e['chemMasterPillsAfterCanisterEject'])
        self.assertEqual(5,e['chemMasterBottleActuallyFilled']['Solution/Solution/Volume'])
        self.assertEqual('GM Water Bottle 5',e['chemMasterBottleActualLabel']['Label/CurrentLabel'])
        self.assertEqual(e['chemMasterBottleActuallyFilled'],e['chemMasterBottleAfterEject'])
        self.assertEqual(10,e['chemMasterBufferAfterBottle']['Solution/Solution/Volume'])
        self.assertEqual(0,e['chemMasterNativeDiscardedTen']['buffer']['Solution/Solution/Volume'])
        self.assertEqual('Transfer',e['chemMasterModeRestored']['ChemMaster/Mode'])
        self.assertEqual([],e['chemMasterFinalEmptySlots']['beakerSlot'])
        self.assertEqual([],e['chemMasterFinalEmptySlots']['outputSlot'])
        self.assertEqual({'initialWater':30,'printedPills':15,'filledBottle':5,'discarded':10,'remainingBuffer':0},e['chemMasterFinalMassAccounting'])

    def test_hand_flash_verifies_all_five_real_uses_and_empty_after_cooldown(self):
        p=read('catalog-functions-verification.json');e=p['evidence']
        rows=e['handFlashActualFiveUses']
        self.assertEqual([4,3,2,1,0],[r['chargesAfter'] for r in rows])
        self.assertEqual(5,len({r['activationReceipt']['operationId'] for r in rows}))
        self.assertTrue(all(r['flashedPresent'] and r['flashedExpired'] for r in rows))
        self.assertTrue(all(r['expiredBySeconds']>=4 for r in rows))
        self.assertEqual(0,e['handFlashEmptyRefused']['flash']['LimitedCharges/LastCharges'])
        self.assertNotIn('FlashedComponent',e['handFlashEmptyRefused']['target']['components'])
        self.assertTrue(p['owned']['nativeFlashTarget']['deletedAfterHandFlash'])

    def test_baton_distinguishes_physical_stamina_and_powered_stamina_critical(self):
        p=read('catalog-functions-verification.json');e=p['evidence']
        self.assertEqual(7,e['batonOffActualHit']['Damageable/Damage/DamageDict[Blunt]'])
        self.assertEqual(14,e['batonOffActualHit']['Stamina/StaminaDamage'])
        self.assertEqual(1000,e['batonOffChargeAfterHit']['Battery/LastCharge'])
        self.assertEqual({'ItemToggle/Activated':True,'Battery/LastCharge':1000},e['batonNativeActivated'])
        self.assertEqual(60,e['batonOnFirstActualHit']['Stamina/StaminaDamage'])
        self.assertFalse(e['batonOnFirstActualHit']['Stamina/Critical'])
        self.assertEqual(900,e['batonOnFirstEnergy']['Battery/LastCharge'])
        self.assertEqual(100,e['batonOnSecondActualHit']['Stamina/StaminaDamage'])
        self.assertTrue(e['batonOnSecondActualHit']['Stamina/Critical'])
        self.assertEqual(0,e['batonOnSecondActualHit']['Damageable/TotalDamage'])
        self.assertEqual(800,e['batonOnSecondEnergy']['Battery/LastCharge'])
        self.assertEqual({'ItemToggle/Activated':False,'Battery/LastCharge':800},e['batonNativeDeactivated'])
        self.assertFalse(e['batonTargetRecoveryObserved']['Stamina/Critical'])
        self.assertFalse(e['batonFinalOperator']['CombatMode/IsInCombatMode'])
        self.assertTrue(e['batonFinalOperator']['Eye/DrawLight'])
        self.assertTrue(all(p['owned'][key]['deletedAfterBaton'] for key in ['nativeBaton','batonOffTarget','batonOnTarget']))

    def test_new_round_cases_keep_their_real_session_and_old_targets_archived(self):
        proof = read('catalog-functions-verification.json')
        old = proof['previousFixtures'][0]
        self.assertNotEqual(old['session'], proof['session'])
        self.assertNotEqual(old['grid'], proof['grid'])
        self.assertNotEqual(old['owned']['clinicalOperator']['net'], proof['owned']['clinicalOperator']['net'])
        for case in proof['cases'].values():
            self.assertIn(case['session'], [old['session'], proof['session']])
            self.assertEqual(proof['server'], case['server'])
        self.assertEqual(old['session'], proof['cases']['instrument_exact_open_and_real_midi_loop']['session'])
        self.assertEqual(proof['session'], proof['cases']['health_analyzer_actual_ui_modes_drop']['session'])

    def test_medical_scan_and_defibrillation_have_real_state_and_negative_control(self):
        e = read('catalog-functions-verification.json')['evidence']
        ui = e['analyzerActualUiBeforeModes']['controls']
        self.assertEqual('5', next(c['text'] for c in ui if c.get('name') == 'DamageLabel'))
        self.assertEqual(['Organs','Chemicals','Body'], list(e['analyzerModes']))
        self.assertIsNone(e['analyzerSelfWholeBody']['HealthAnalyzer/CurrentBodyPart'])
        self.assertGreater(e['analyzerRangeDistance'], 2.5)
        self.assertIsNone(e['analyzerRangeStopped']['HealthAnalyzer/ScannedEntity'])
        self.assertFalse(e['analyzerRangeStopped']['ItemToggle/Activated'])
        self.assertEqual('Dead', e['defibOffRefused']['patient']['MobState/CurrentState'])
        self.assertEqual(e['defibChargedBefore']['Battery/LastCharge'], e['defibOffRefused']['cell']['Battery/LastCharge'])
        self.assertEqual('Critical', e['defibRevivedActual']['MobState/CurrentState'])
        self.assertLess(e['defibRevivedActual']['Damageable/Damage/DamageDict[Asphyxiation]'], e['defibBeforeZap']['patient']['Damageable/Damage/DamageDict[Asphyxiation]'])
        self.assertLess(e['defibChargeSpent']['Battery/LastCharge'], e['defibBeforeZap']['cell']['Battery/LastCharge'])
        for slot in ['body_part_slot_right hand','body_part_slot_left hand']:
            self.assertEqual(1, len(e['defibTwoHandsOccupied'][slot]))
            self.assertEqual([], e['defibHandsFreed'][slot])

    def test_component_queue_only_marks_exact_reviewed_medical_routes(self):
        queue = read('catalog-function-queue.json')
        rows = {r['component']: r for r in queue['components']}
        for key in ['HealthAnalyzer','Defibrillator','MultiHandedItem']:
            self.assertEqual('partially_reviewed', rows[key]['reviewStatus'])
            self.assertEqual('scoped_routes_only', rows[key]['gameplayVerification'])
            self.assertTrue(rows[key]['testedRecipeIds'])
            self.assertTrue(rows[key]['remainingChecks'])
            self.assertFalse(rows[key]['allMatchingVariantsVerified'])

    def test_chair_and_pulling_use_native_links_and_real_motion(self):
        proof = read('catalog-functions-verification.json')
        e = proof['evidence']
        self.assertIsNotNone(e['chairSelfBuckled']['Buckle/BuckledTo'])
        self.assertIsNone(e['chairSelfReleased']['Buckle/BuckledTo'])
        self.assertEqual(int(proof['owned']['nativeChair']['uid']), e['chairGuestDragBuckled']['Buckle/BuckledTo'])
        self.assertIsNone(e['chairGuestReleased']['Buckle/BuckledTo'])
        self.assertIsNone(e['chairGuestOperatorNotBuckled']['Buckle/BuckledTo'])
        self.assertGreater(e['pullCrateMovedDistance'], .4)
        self.assertIsNotNone(e['pullBothLinks']['crate']['Pullable/PullJointId'])
        for key in ['pullReleasedBothLinks', 'pullVerbStopped']:
            self.assertIsNone(e[key]['actor']['Puller/Pulling'])
            self.assertIsNone(e[key]['crate']['Pullable/Puller'])
            self.assertIsNone(e[key]['crate']['Pullable/PullJointId'])

    def test_locker_and_lathe_proof_records_actual_access_contents_and_output(self):
        proof = read('catalog-functions-verification.json'); e = proof['evidence']
        self.assertEqual({'Lock/Locked':True,'EntityStorage/Open':False},e['lockerPassengerRefused'])
        self.assertFalse(e['lockerCaptainAllowed']['Lock/Locked'])
        self.assertTrue(e['lockerNativeOpened']['EntityStorage/Open'])
        self.assertEqual({'Lock/Locked':True,'EntityStorage/Open':False},e['lockerLockedOpenRefused'])
        guest = proof['owned']['lockerGuest']['net']
        self.assertIn(guest,e['lockerGuestCaptured']['entity_storage'])
        self.assertNotIn(guest,e['lockerGuestReleasedContents']['entity_storage'])
        self.assertEqual(3000,e['latheSteelLoaded']['MaterialStorage/Storage[Steel]'])
        self.assertEqual('CrowbarGreen',e['latheOutputIdentity']['prototype'])
        self.assertEqual(1,len(e['latheActualPrintedCrowbar']))
        self.assertLess(e['latheAfterPrintMaterials']['MaterialStorage/Storage[Steel]'],e['latheBeforePrintMaterials']['MaterialStorage/Storage[Steel]'])
        self.assertEqual(1,e['latheEjectedSheetCount']['Stack/Count'])
        self.assertEqual(100,e['latheBeforeEjectSteel']['MaterialStorage/Storage[Steel]']-e['latheAfterEjectSteel']['MaterialStorage/Storage[Steel]'])
        self.assertEqual(50000,e['factoryActualCapacityCharged']['Battery/MaxCharge'])

    def test_kitchen_uses_actual_input_output_chemistry_and_original_receipts(self):
        proof = read('catalog-functions-verification.json'); e = proof['evidence']
        dough = proof['owned']['microwaveDough']['net']
        self.assertIn(dough,e['microwaveDoughInserted']['microwave_entity_container'])
        self.assertNotIn(dough,e['microwaveDoughEjected']['microwave_entity_container'])
        self.assertEqual(dough,e['microwaveEjectedSameDough']['entity'])
        self.assertEqual(10,e['microwaveSelected10']['Microwave/CurrentCookTimerTime'])
        self.assertEqual('FoodBreadPlain',e['microwaveBreadIdentity']['prototype'])
        self.assertEqual(1,len(e['microwaveActualBreadAfterOriginalStart']))
        self.assertNotIn(dough,e['microwaveFinishedContents']['microwave_entity_container'])
        self.assertEqual('completed',e['microwaveOriginalStartReceipt']['state'])
        def reagents(key):return {r['ReagentId']:r['Quantity'] for r in e[key]['Solution/Solution/Contents']}
        self.assertEqual({'JuiceApple':10},reagents('grinderActualAppleJuice'))
        self.assertEqual({'JuiceApple':10,'Nutriment':10,'Vitamin':4},reagents('grinderActualGroundApple'))
        self.assertEqual(reagents('grinderActualGroundApple'),reagents('grinderDetachedContents'))
        self.assertEqual({'JuiceApple':20,'Nutriment':20,'Vitamin':8},reagents('grinderAutoFinalSameSolution'))
        self.assertEqual('Off',e['grinderAutoRestoredOff']['ReagentGrinder/AutoMode'])
        self.assertEqual('completed',e['grinderOriginalOffReceipt']['state'])

    def test_rollerbed_uses_same_item_real_transport_and_fold_negative_positive(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        self.assertEqual({'Foldable/IsFolded':False,'Strap/Enabled':True},e['rollerNativeDeployed'])
        self.assertEqual({'Foldable/IsFolded':True,'Strap/Enabled':False},e['rollerNativeFoldedAgain'])
        self.assertEqual([proof['owned']['foldedRoller']['net']],e['rollerReturnedSameToHand'])
        self.assertFalse(e['rollerOccupiedFoldRefused']['roller']['Foldable/IsFolded'])
        self.assertGreater(e['rollerOriginalDelayedMotionDistance'],.4)
        self.assertEqual(proof['owned']['foldedRoller']['net'],e['rollerOriginalTransportPatientStillAttached']['parent'])
        self.assertIsNone(e['rollerPatientNativeReleased']['Buckle/BuckledTo'])
        self.assertTrue(e['rollerEmptyFoldPositive']['Foldable/IsFolded'])

    def test_wield_matrix_has_individual_native_proof_for_every_source_candidate(self):
        proof=read('catalog-functions-verification.json');m=proof['evidence']['wieldMatrix']
        queue=read('catalog-function-queue.json')
        self.assertEqual(queue['inventory']['sha256'],m['inventorySha256'])
        self.assertEqual(135,m['candidateCount'])
        self.assertEqual(135,len(m['rows']))
        self.assertEqual(135,len({row['id'] for row in m['rows']}))
        for row in m['rows']:
            with self.subTest(item=row['id']):
                self.assertEqual('passed',row['status'])
                self.assertFalse(row['before']['Wieldable/Wielded'])
                self.assertTrue(row['wielded']['Wieldable/Wielded'])
                self.assertFalse(row['unwielded']['Wieldable/Wielded'])
                self.assertEqual(1+row['before']['Wieldable/FreeHandsRequired'],sum(map(len,row['handsWielded'].values())))
                self.assertEqual(1,sum(map(len,row['handsUnwielded'].values())))
                self.assertEqual(0,sum(map(len,row['handsAfterDrop'].values())))
                self.assertIsNone(row['deleted']['MetaData/NetEntity'])
                self.assertTrue(row['operations'])
        zero_hands=[r for r in m['rows'] if r['before']['Wieldable/FreeHandsRequired']==0]
        self.assertEqual(['CyborgEnergySwordDouble'],[r['id'] for r in zero_hands])

    def test_special_pickup_and_drop_require_real_precondition_changes(self):
        proof=read('catalog-functions-verification.json');e=proof['evidence']
        holy=proof['owned']['wieldMatrix_HolyChainsaw']['net']
        self.assertTrue(e['holyStockUnremoveablePresent'])
        self.assertEqual([holy],[item for es in e['holyStockDropRefusedHands'].values() for item in es])
        self.assertNotIn('UnremoveableComponent',e['holyUnremoveableRemoved'])
        self.assertTrue(all(not es for es in e['holySameItemDropFreedHands'].values()))
        self.assertEqual(holy,e['holySameItemDroppedEntity']['entity'])
        broom=proof['owned']['wieldMatrix_MagicBroomstickVehicle']['net']
        self.assertEqual(int(broom),e['wieldBroomDefaultUseObserved']['buckle']['Buckle/BuckledTo'])
        self.assertIsNone(e['broomNativeDismounted']['Buckle/BuckledTo'])
        self.assertTrue(all(not es for es in e['broomDriverHandFreed'].values()))
        self.assertTrue(e['broomNativeFoldedForPickup']['Foldable/IsFolded'])
        self.assertEqual([broom],[item for es in e['broomSameFoldedPickedUp'].values() for item in es])

    def test_midi_proof_distinguishes_real_loop_channels_and_band_limitations(self):
        e = read('catalog-functions-verification.json')['evidence']
        ticks = e['midiActualLoopHistory']
        self.assertTrue(all(frame['IsMidiOpen'] for frame in ticks))
        self.assertTrue(any(b['PlayerTick'] < a['PlayerTick'] for a, b in zip(ticks, ticks[1:])))
        self.assertFalse(e['midiLoopStopped']['IsMidiOpen'])
        filtered = e['channelsActualClearResult']
        self.assertFalse(filtered['Instrument/AllowPercussion'])
        self.assertFalse(filtered['Instrument/FilteredChannels[9]'])
        for channel in range(16):
            self.assertEqual(channel != 9, filtered[f'Instrument/FilteredChannels[{channel}]'])
            self.assertFalse(e['channelsAllRestored'][f'Instrument/FilteredChannels[{channel}]'])
        self.assertIsNotNone(e['bandServerJoined']['Instrument/Master'])
        self.assertEqual(e['bandServerJoined'], e['bandButtonAfterNativeToggle'])
        self.assertIsNone(e['bandNativeCloseDetached']['Instrument/Master'])
        self.assertFalse(e['bandNativeCloseDetached']['Instrument/Playing'])
        self.assertFalse(e['bandMasterStopped']['Instrument/Playing'])

    def test_viper_actual_spent_cartridge_magazine_wall_and_cleanup_are_confirmed(self):
        import hashlib
        proof=read('catalog-functions-verification.json');e=proof['evidence'];root=HERE.parents[2]
        before=e['gunNativeActualShotBefore'];after=e['gunNativeActualShotAfter']
        self.assertFalse(before['round']['CartridgeAmmo/Spent'])
        self.assertTrue(after['round']['CartridgeAmmo/Spent'])
        self.assertEqual('BulletPistol',after['round']['CartridgeAmmo/Prototype'])
        self.assertEqual(14,before['magazine']['unspawnedCount'])
        self.assertEqual(13,after['magazine']['unspawnedCount'])
        self.assertEqual(0,before['wall']['Damageable/TotalDamage'])
        self.assertEqual(6,after['wall']['Damageable/TotalDamage'])
        self.assertEqual(6,after['wall']['Damageable/Damage/DamageDict[Piercing]'])
        self.assertFalse(e['gunNativeActualAutocycledRound']['CartridgeAmmo/Spent'])
        self.assertEqual(e['gunNativeOriginalObserverFields'],e['gunNativeFinalObserver'])
        self.assertEqual(0,e['gunNativeFinalObserver']['Damageable/TotalDamage'])
        self.assertEqual(e['gunNativeOriginalAmbient'],e['gunNativeAmbientActuallyRestored'])
        self.assertTrue(proof['owned']['gunNativePistol']['deletedHeldWithoutDrop'])
        for key in ['gunNativeMagazine','gunNativeChamberOriginalRound','gunNativeRoundAfterShot','gunNativeClearWall']:
            self.assertTrue(proof['owned'][key]['deletedAfterGunShot'])
        visual=e['gunNativeVisualReview'];self.assertEqual(('14+1','13+1'),(visual['beforeHud'],visual['afterHud']))
        self.assertEqual(2,len(visual['images']))
        for pin in visual['images']:
            self.assertEqual(pin['sha256'],hashlib.sha256((root/pin['path']).read_bytes()).hexdigest())
        case=proof['cases']['gun_native_bounded_semiauto_real_cartridge_wall_hit_and_cleanup']
        self.assertEqual('passed',case['status'])
        self.assertFalse(any(r['op'].startswith('vv.write') and any(part in str(r.get('arguments',{})) for part in ['/Gun/','/CartridgeAmmo/','/BallisticAmmoProvider/','/Damageable/']) for r in case['receipts']))

    def test_viper_native_bolt_and_both_rack_paths_preserve_ejected_live_cartridges(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];n='BallisticAmmoProvider/UnspawnedCount'
        self.assertEqual(15,e['gunControlsBeforeNativeBoltClose'][n]);self.assertEqual(14,e['gunControlsAfterNativeBoltClose'][n]);self.assertEqual(13,e['gunControlsAfterSecondClose'][n])
        self.assertFalse(e['gunControlsFirstNativeChamber']['CartridgeAmmo/Spent'])
        self.assertEqual(e['gunControlsFirstNativeChamber'],e['gunControlsNativeReleasedOriginalRound']['fields'])
        self.assertNotEqual(e['gunControlsFirstNativeChamber']['MetaData/NetEntity'],e['gunControlsSecondNativeChamber']['MetaData/NetEntity'])
        self.assertEqual(12,e['gunControlsAfterVerbRack']['magazine'][n]);self.assertEqual(11,e['gunControlsAfterInHandRack']['magazine'][n])
        for label in ['gunControlsAfterVerbRack','gunControlsAfterInHandRack']:
            self.assertFalse(e[label]['newChamber']['CartridgeAmmo/Spent']);self.assertFalse(e[label]['oldRound']['CartridgeAmmo/Spent'])
        self.assertTrue(e['gunControlsAfterInHandRack']['bolt']['ChamberMagazineAmmoProvider/BoltClosed'])
        self.assertEqual('reconciled',p['cases']['gun_native_rack_verb_and_activate_hand_actual_cartridge_cycle']['status'])
        self.assertEqual('dispatched',e['gunControlsOriginalInHandRackReceipt']['status'])
        for pin in e['gunControlsActualSourcePins']:
            self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())

    def test_viper_magazine_negative_has_empty_slot_positive_recovery_and_complete_cleanup(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];o=p['owned']
        self.assertEqual([],e['gunControlsAfterNativeMagazineEject']['containers']['gun_magazine'])
        self.assertEqual([o['gunControlsMagazine']['net']],e['gunControlsAfterNativeMagazineReinsert']['containers']['gun_magazine'])
        no=e['gunControlsActualInvalidMagazineRefusal'];self.assertEqual([],no['gun']['containers']['gun_magazine'])
        self.assertTrue(any(es==[o['gunControlsWrongMagazine']['net']] for hand,es in no['actor']['containers'].items() if hand.endswith(' hand')))
        self.assertEqual(e['gunControlsBeforeInvalidMagazine']['gun']['containers']['gun_chamber'],no['gun']['containers']['gun_chamber'])
        self.assertEqual([o['gunControlsMagazine']['net']],e['gunControlsPositiveMagazineAfterRefusal']['containers']['gun_magazine'])
        self.assertEqual('FullAuto',e['gunControlsActualFullAutoSelected']['Gun/SelectedMode'])
        self.assertEqual(e['gunControlsOriginalFireMode'],e['gunControlsOriginalFireModeRestored'])
        self.assertTrue(o['gunControlsViper']['deletedHeldAfterControls']);self.assertTrue(o['gunControlsWrongMagazine']['deletedAfterNativeNegative'])
        for key in ['gunControlsMagazine','gunControlsRoundOne','gunControlsRoundTwo','gunControlsRoundThree','gunControlsRoundFour']:
            self.assertTrue(o[key]['deletedAfterGunControls'])
        self.assertEqual({'CombatMode/IsInCombatMode':False,'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['gunControlsFinalHealth'])
        self.assertTrue(all(not es for hand,es in e['gunControlsFinalActor']['containers'].items() if hand.endswith(' hand')))

    def test_seven_ordinary_dice_have_actual_planned_rolls_ranges_examine_and_cleanup(self):
        import hashlib
        p=read('catalog-functions-verification.json');m=p['evidence']['diceNativeMatrix'];root=HERE.parents[2]
        inv=json.loads((root/m['inventoryPath']).read_text(encoding='utf8'));all_dice={i['id'] for i in inv['items'] if 'Dice' in i['effectiveComponents']}
        self.assertEqual(m['inventorySha256'],hashlib.sha256((root/m['inventoryPath']).read_bytes()).hexdigest())
        self.assertEqual({'DiceOfFate'},set(m['excludedSpecial']));self.assertEqual(all_dice-{'DiceOfFate'},{r['id'] for r in m['rows']});self.assertEqual(7,m['candidateCount'])
        pairs={(r['id'],r['scenario']) for r in read('catalog-functions-cases.json')['cases']}
        for row in m['rows']:
            with self.subTest(proto=row['id']):
                s=row['stock'];values={(n-s['Dice/Offset'])*s['Dice/Multiplier'] for n in range(1,s['Dice/Sides']+1)}
                self.assertEqual(values,set(row['allowedValues']));self.assertEqual('passed',row['status']);self.assertEqual(3,len(row['rolls']))
                actual=[t['fields']['Dice/CurrentValue'] for t in row['rolls']];self.assertTrue(set(actual)<=values);self.assertTrue(any(v!=s['Dice/CurrentValue'] for v in actual))
                needle='Она приземлилась на [color=white]'+str(actual[-1])+'[/color].';self.assertTrue(any(needle in (c.get('text') or '') for c in row['actualExamine']['controls']))
                self.assertTrue(p['owned'][row['fixtureKey']]['deletedAfterDiceMatrix']);self.assertIn((row['id'],'item.dice.native.roll'),pairs)
        by={r['id']:r for r in m['rows']};self.assertEqual(list(range(10)),by['d10Dice']['allowedValues']);self.assertEqual(list(range(0,100,10)),by['PercentileDie']['allowedValues'])
        self.assertFalse(any(r['op'].startswith('vv.write') for r in p['cases'][m['case']]['receipts']))
        for pin in m['sourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((root/pin['path']).read_bytes()).hexdigest())

    def test_cards_shuffle_faces_split_join_and_single_roundtrip_preserve_all_original_ids(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['cardsNativeBeforeShuffle'];after=e['cardsNativeAfterShuffle']
        self.assertEqual(53,before['count']);self.assertEqual(53,after['count']);self.assertNotEqual([c['net'] for c in before['cards']],[c['net'] for c in after['cards']]);self.assertEqual({c['net'] for c in before['cards']},{c['net'] for c in after['cards']})
        self.assertTrue(all(c['flipped'] is False for c in e['cardsNativeActualAllFacesUp']['cards']));self.assertTrue(all(c['flipped'] is True for c in e['cardsNativeActualAllFacesDownRestored']['cards']))
        self.assertEqual(e['cardsNativeBeforeFaceOrganize']['cards'],e['cardsNativeActualAllFacesDownRestored']['cards'])
        split=e['cardsNativeActualSplit'];self.assertEqual((27,26),(split['original']['count'],split['new']['count']));a={c['net'] for c in split['original']['cards']};b={c['net'] for c in split['new']['cards']};self.assertFalse(a&b);self.assertEqual({c['net'] for c in before['cards']},a|b)
        self.assertEqual(e['cardsNativeBeforeSplit']['cards'],e['cardsNativeActualRejoined53']['cards']);self.assertIsNone(e['cardsNativeSplitConsumedByJoin']['MetaData/NetEntity'])
        self.assertEqual(52,e['cardsNativeAfterSingleDraw']['count']);self.assertEqual(e['cardsNativeBeforeSingleDraw']['cards'][:-1],e['cardsNativeAfterSingleDraw']['cards'])
        self.assertFalse(e['cardsNativeSingleActualFaceUp']['Card/Flipped']);self.assertEqual(e['cardsNativeSingleBeforeFlip'],e['cardsNativeSingleOriginalFaceRestored']);self.assertEqual(e['cardsNativeBeforeSingleDraw']['cards'],e['cardsNativeSingleReturned53']['cards'])
        self.assertEqual('reconciled',p['cases']['cards_native_split_join_recovery_exact53_and_original_order']['status'])

    def test_actual_two_card_hand_and_complete53_child_cleanup_are_verified(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];r=e['cardsNativeActualTwoCardHand'];self.assertEqual((51,2),(r['deck']['count'],r['hand']['count']))
        self.assertEqual({c['net'] for c in e['cardsNativeBeforeHandRoute']['cards'][-2:]},{c['net'] for c in r['hand']['cards']});self.assertTrue(all(c['flipped'] is False for c in e['cardsNativeActualHandFacesUp']['cards']));self.assertEqual(r['hand']['cards'],e['cardsNativeOriginalHandFacesRestored']['cards'])
        self.assertEqual({c['net']:c['flipped'] for c in e['cardsNativeBeforeHandRoute']['cards']},{c['net']:c['flipped'] for c in e['cardsNativeHandReturnedOriginal53']['cards']});self.assertIsNone(e['cardsNativeHandConsumedByJoin']['MetaData/NetEntity'])
        self.assertTrue(p['owned']['cardsNativeBlackDeck']['deletedAfterNativeCards']);self.assertEqual(53,len(e['cardsNativeAll53ActuallyDeleted']));self.assertTrue(all(v is None for v in e['cardsNativeAll53ActuallyDeleted'].values()))
        for i in range(53):self.assertTrue(p['owned']['cardsNativeChild_'+str(i)]['deletedAfterNativeCards'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['cardsNativeFinalHealth']);self.assertTrue(all(not es for h,es in e['cardsNativeFinalActor']['containers'].items() if h.endswith(' hand')))
        for pin in e['cardsNativeActualSourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())
        for name,c in p['cases'].items():
            if name.startswith('cards_native_'):self.assertFalse(any(r['op'].startswith('vv.write') for r in c['receipts']))

    def test_flatpack_wrong_tool_refusal_and_original_native_unpack_result_are_real(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];o=p['owned']
        self.assertEqual(e['flatpackNativeOriginalConfig'],e['flatpackNativeActualWrongToolRefusal'])
        self.assertEqual('ChemistryHotplate',e['flatpackNativeOriginalConfig']['Flatpack/Entity']);self.assertEqual('Pulsing',e['flatpackNativeOriginalConfig']['Flatpack/QualityNeeded'])
        self.assertEqual('ChemistryHotplate',e['flatpackNativeActualOutput']['prototype']);self.assertIsNone(e['flatpackNativeActualInputConsumed']['MetaData/NetEntity']);self.assertTrue(o['flatpackNativeHotplatePack']['consumedByNativeUnpack'])
        self.assertEqual('reconciled',p['cases']['flatpack_native_wrong_tool_then_pulsing_unpack_real_hotplate_cleanup']['status'])
        self.assertEqual('dispatched',e['flatpackNativeOriginalUnpackReceipt']['status'])
        for key in ['flatpackNativeScrewdriver','flatpackNativeMultitool','flatpackNativeActualHotplate']:self.assertTrue(o[key]['deletedAfterNativeFlatpack'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['flatpackNativeFinalHealth'])
        for name,c in p['cases'].items():
            if name.startswith('flatpack_native_'):self.assertFalse(any(r['op'].startswith('vv.write') for r in c['receipts']))

    def test_four_real_glass_refines_include_unlit_control_fuel_outputs_and_eyes(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];m=e['glassRefineNativeMatrix'];self.assertEqual(4,m['candidateCount']);self.assertEqual({'BrokenBottle','DimLightBulb','ExteriorLightTube','FoodGlasstle'},{r['id'] for r in m['rows']})
        no=e['glassRefineActualUnlitRefusal'];self.assertIsNotNone(no['target']['MetaData/NetEntity']);self.assertEqual(100,no['fuelVolume']);self.assertTrue(all(v is False for v in no['welder'].values()))
        pairs={(r['id'],r['scenario']) for r in read('catalog-functions-cases.json')['cases']}
        for r in m['rows']:
            self.assertEqual('passed',r['status']);self.assertEqual(1,r['outputUnits']);self.assertEqual('SheetGlass1',r['actualOutput']['prototype']);self.assertIsNone(r['inputConsumed']['MetaData/NetEntity']);self.assertLessEqual(r['fuelAfter'],r['fuelBefore']-3);self.assertTrue(p['owned'][r['fixtureKey']]['consumedByNativeRefine']);self.assertTrue(p['owned'][r['outputKey']]['deletedAfterNativeRefine']);self.assertIn((r['id'],'item.tool.refine.glass'),pairs)
        self.assertEqual({'Blindable/EyeDamage':0,'Blindable/IsBlind':False},e['glassRefineOriginalEyeFields']);self.assertEqual(e['glassRefineOriginalEyeFields'],e['glassRefineFinalEyeFields']);self.assertEqual(e['glassRefineOriginalHealth'],e['glassRefineFinalHealth']);self.assertEqual([],e['glassRefineFinalActor']['containers']['head'])
        for key in ['glassRefineMask','glassRefineWelder']:self.assertTrue(p['owned'][key]['deletedAfterNativeRefine'])
        self.assertIsNone(e['glassRefineFuelChildDeleted']['MetaData/NetEntity']);self.assertFalse(any(r['op'].startswith('vv.write') for r in p['cases'][m['case']]['receipts']))
        for pin in m['sourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())

    def test_crayon_real_ui_selection_stock_charge_and_last_charge_are_distinct(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];o=p['owned'];self.assertEqual('failed',e['crayonNativeOriginalClippedChoiceReceipt']['status']);self.assertIn('covered or clipped',e['crayonNativeOriginalClippedChoiceReceipt']['error']);self.assertEqual(25,e['crayonNativeAfterFailedClippedChoice']['LimitedCharges/LastCharges'])
        self.assertEqual('like',e['crayonNativeActualLikeSelected']['Crayon/SelectedState']);self.assertEqual(25,e['crayonNativeActualLikeSelected']['LimitedCharges/LastCharges']);self.assertEqual(24,e['crayonNativeActualFirstCharge']['LimitedCharges/LastCharges'])
        first=e['crayonNativeActualFirstDecalGrid']['DecalGrid/ChunkCollection'];self.assertEqual(2,first['version']);self.assertEqual(1,len(first['nodes']));n=first['nodes'][0];self.assertEqual({'0':'6,7'},n['decals']);self.assertEqual('like',n['node']['id']);self.assertEqual('#00B7EFFF',n['node']['color']);self.assertTrue(n['node']['cleanable'])
        setup=e['crayonNativeOneChargeActualPrepared'];self.assertEqual(1,setup['LimitedCharges/LastCharges']);self.assertTrue(setup['Crayon/DeleteEmpty']);self.assertIsNone(e['crayonNativeActuallyExhausted']['MetaData/NetEntity']);self.assertTrue(o['crayonNativeBlue']['consumedByNativeLastDraw'])
        two=e['crayonNativeActualTwoDecals'];entries=[(str(k),pos,n['node']) for n in two['nodes'] for k,pos in n['decals'].items()];self.assertEqual(2,len(entries));self.assertEqual({'6,7','6.25,7'},{pos for _,pos,_ in entries});self.assertTrue(all(n['id']=='like' and n['color']=='#00B7EFFF' and n['cleanable'] for _,_,n in entries))
        self.assertEqual(1,sum(r['op'].startswith('vv.write') for r in p['cases']['crayon_native_one_remaining_charge_prepared_then_real_last_draw_deletes']['receipts']))

    def test_native_soap_floor_cleaner_restores_actual_grid_without_decal_writes(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];self.assertEqual({'FloorCleaner/Radius':1,'FloorCleaner/CleanDelay':12,'FloorCleaner/ReagentPerDecal':1},e['crayonNativeSoapStock']['fields']);self.assertNotIn('AbsorbentComponent',e['crayonNativeSoapStock']['entity']['components'])
        self.assertEqual(e['crayonNativeOriginalDecalGrid']['DecalGrid/ChunkCollection'],e['crayonNativeFloorActuallyCleaned']);self.assertEqual({'version':2,'nodes':[]},e['crayonNativeFloorActuallyCleaned']);self.assertEqual('Plating',e['crayonNativeFloorStillPlating']['tiles'][0]['id']);self.assertTrue(p['owned']['crayonNativeCleanupSoap']['deletedAfterNativeFloorClean']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['crayonNativeFinalHealth'])
        c=p['cases']['crayon_native_soap_floor_cleaner_removes_two_real_marks_and_cleanup'];self.assertEqual('passed',c['status']);self.assertFalse(any(r['op'].startswith('vv.write') for r in c['receipts']))
        for pin in e['crayonNativeActualSourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())

    def test_agent_card_native_copy_has_real_locked_negative_literal_union_and_number(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];a=e['agentCardNativeOriginal'];src=e['agentCardNativeOriginalSource'];no=e['agentCardNativeActualLockedCopyRefusal'];yes=e['agentCardNativeActualCopy']
        self.assertEqual(a['Access/Tags'],no['Access/Tags']);self.assertEqual(a['NanoChatCard/Number'],no['NanoChatCard/Number']);self.assertTrue(no['Lock/Locked']);self.assertFalse(yes['Lock/Locked'])
        self.assertEqual(set(a['Access/Tags'])|set(src['Access/Tags']),set(yes['Access/Tags']));self.assertEqual(36,len(yes['Access/Tags']));self.assertEqual(src['NanoChatCard/Number'],yes['NanoChatCard/Number']);self.assertEqual(src,e['agentCardNativeSourcePreservedAfterCopy'])
        for f in ['IdCard/FullName','IdCard/JobTitle','IdCard/JobIcon','MetaData/EntityName']:self.assertEqual(a[f],yes[f])
        self.assertEqual(2,sum(r['op'].startswith('vv.write') for r in p['cases']['agent_id_native_locked_copy_refusal_then_real_access_union_and_number']['receipts']))

    def test_agent_real_ui_job_uses_annotated_backing_and_restores_observed_values(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];actual=e['agentCardNativeActualUiEdited'];self.assertEqual('GM Catalog Test',actual['IdCard/FullName']);self.assertEqual('GM Event Test',actual['IdCard/_jobTitle']);self.assertEqual(7777,actual['NanoChatCard/Number']);self.assertIn('GM Event Test',actual['MetaData/EntityName'])
        caveat=e['agentCardNativeVvJobFieldCaveat'];self.assertIsNone(caveat['getterRead']);self.assertEqual('GM Event Test',caveat['actualBackingValue']);self.assertFalse(caveat['originalPreeditBackingRead']);self.assertEqual('',caveat['originalPreeditEmptyJobUi'])
        self.assertEqual('reconciled',p['cases']['agent_id_native_real_editor_focus_exit_trim_name_job_number_and_restore']['status']);self.assertEqual(e['agentCardNativeBeforeUiEdit'],e['agentCardNativeUiLegacyFieldsRestored']);restored=e['agentCardNativeUiIdentityRestored'];self.assertIsNone(restored['IdCard/FullName']);self.assertIsNone(restored['IdCard/_jobTitle']);self.assertEqual(715,restored['NanoChatCard/Number'])
        for name,c in p['cases'].items():
            if name.startswith('agent_id_native_') and name!='agent_id_native_locked_copy_refusal_then_real_access_union_and_number':self.assertFalse(any(r['op'].startswith('vv.write') for r in c['receipts']))

    def test_agent_native_icon_preserves_access_and_exact_own_fixtures_are_cleaned(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['agentCardNativeBeforeIconChoice'];after=e['agentCardNativeActualLawyerIcon'];self.assertEqual('адвокат',e['agentCardNativeActualIconButton']['tooltip']);self.assertEqual('JobIconLawyer',after['IdCard/JobIcon']);self.assertEqual(before['Access/Tags'],after['Access/Tags'])
        for key in ['agentCardNativeOwn','agentCardNativeSource']:self.assertTrue(p['owned'][key]['deletedAfterNativeAgentCard'])
        self.assertEqual(e['agentCardNativeOriginalSource'],e['agentCardNativeFinalSourcePreserved']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['agentCardNativeFinalHealth']);self.assertTrue(all(not es for h,es in e['agentCardNativeFinalActor']['containers'].items() if h.endswith(' hand')))
        for pin in e['agentCardNativeActualSourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())

    def test_native_cash_deposit_consumes_original_and_credits_only_own_actual_bank(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['stationContextBankBeforeActualCash'];after=e['stationContextBankAfterActualCash'];self.assertEqual(100,e['stationContextCash100Stock']['Stack/Count']);self.assertEqual(0,e['stationContextCash100Stock']['StaticPrice/Price']);self.assertEqual('Cargo',e['stationContextCashConsoleStock']['CargoOrderConsole/Account']);self.assertFalse(e['stationContextCashConsoleStock']['ApcPowerReceiver/Powered'])
        self.assertEqual(2000,before['StationBankAccount/Accounts']['Cargo']);self.assertEqual(2100,after['StationBankAccount/Accounts']['Cargo']);self.assertEqual(before['StationBankAccount/NextIncomeTime'],after['StationBankAccount/NextIncomeTime']);self.assertFalse(e['stationContextCashActualTiming']['incomeBoundaryCrossed']);self.assertEqual(0,e['stationContextCashActualTiming']['cargoPassiveWeight'])
        for k in ['Engineering','Medical','Science','Security','Service']:self.assertEqual(before['StationBankAccount/Accounts'][k],after['StationBankAccount/Accounts'][k])
        self.assertIsNone(e['stationContextActualCashConsumed']['MetaData/NetEntity']);self.assertTrue(p['owned']['stationContextCash100']['consumedByNativeCashDeposit']);self.assertTrue(p['owned']['stationContextCashConsole']['deletedAfterNativeCash'])

    def test_native_station_context_detaches_before_zero_child_delete_and_preserves_originals(self):
        import hashlib
        p=read('catalog-functions-verification.json');e=p['evidence'];s=p['owned']['stationContextOwnStation'];self.assertEqual([''],e['stationContextOriginalOwningStationPrinted']);self.assertEqual(['1'],e['stationContextOriginalStationCountPrinted']);self.assertEqual(['2'],e['stationContextStationCountAfterSpawn']);self.assertEqual(0,e['stationContextNewStationIdentity']['Transform/ChildCount']);self.assertEqual(str(e['stationContextNewStationIdentity']['MetaData/NetEntity']),s['net'])
        self.assertEqual(['1'],e['stationContextActualOneGridCount']);self.assertEqual(str(e['stationContextActualGridMember']['StationMember/Station']),s['uid']);self.assertEqual(['0'],e['stationContextActuallyDetachedEmptyGridSet']);self.assertEqual([''],e['stationContextGridOwnerActuallyNull']);self.assertIsNone(e['stationContextGridMemberActuallyRemoved']['StationMember/Station']);self.assertEqual(0,e['stationContextEmptyStationBeforeDelete']['Transform/ChildCount'])
        self.assertTrue(s['deletedAfterNativeContext']);self.assertIsNone(e['stationContextOwnStationActuallyDeleted']['MetaData/NetEntity']);self.assertEqual(e['stationContextOriginalStationListPrinted'],e['stationContextOriginalStationsActuallyRestored']);self.assertEqual(['1'],e['stationContextStationCountRestored']);self.assertEqual(e['stationContextOriginalGrid']['entity'],e['stationContextGridSurvivedDetach']['entity']);self.assertEqual(e['stationContextOriginalActor']['entity'],e['stationContextFinalActor']['entity'])
        self.assertFalse(e['stationContextRetainedNavMap']['presentBefore']);self.assertTrue(e['stationContextRetainedNavMap']['presentAfter']);self.assertTrue(e['stationContextRetainedNavMap']['reason']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['stationContextFinalHealth'])
        for pin in e['stationContextActualSourcePins']:self.assertEqual(pin['sha256'],hashlib.sha256((HERE.parents[2]/pin['path']).read_bytes()).hexdigest())

    def test_native_peaceful_pull_links_joint_release_and_physical_displacement_are_real(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];o=p['owned'];up=e['pullNativeActualAttached'];self.assertEqual(o['pullNativeSteelCrate']['uid'],str(up['actor']['Puller/Pulling']));self.assertEqual(o['clinicalOperator']['uid'],str(up['crate']['Pullable/Puller']));self.assertTrue(up['crate']['Pullable/PullJointId'])
        no=e['pullNativeReleaseActuallyStillClear'];self.assertIsNone(no['actor']['Puller/Pulling']);self.assertIsNone(no['crate']['Pullable/Puller']);self.assertIsNone(no['crate']['Pullable/PullJointId']);self.assertEqual(e['pullNativeOriginalCrate']['Physics/FixedRotation'],no['crate']['Physics/FixedRotation']);self.assertTrue(o['pullNativeSteelCrate']['deletedAfterNativePull']);self.assertNotEqual(e['pullNativeObservedPoseChange']['before'],e['pullNativeObservedPoseChange']['after'])
        for key in ['pull_native_peaceful_owned_crate_joint_and_real_release_cleanup','pull_native_original_joint_release_reconciled_crate_cleanup_and_canonical_pose']:self.assertEqual('reconciled',p['cases'][key]['status'])
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['pullNativeFinalHealth'])

    def test_tp_native_locale_and_retained_motion_caveats_preserve_actual_observations(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];v=e['pullNativeTpLocaleControl'];self.assertEqual('tp 5.5 7.5 57',v['failedCommand']);self.assertEqual('tp 5,5 7,5 57',v['correctedCommand']);self.assertEqual([5.5,7.5],v['actualCanonical']);self.assertTrue(any('Использование: tp' in x.get('data',{}).get('text','') for x in e['pullNativeOriginalTpConsoleDelta']['events']))
        movement=e['climbNativeOriginalCleanupMovedAfterSuccessfulTp'];self.assertTrue(movement['successfulOriginalConsole']);self.assertGreater(len(movement['trajectoryEvents']),2);card=next(c for c in read('recipes.json') if c['id']=='entity.teleport-self');self.assertIn('culture',card['procedure']);self.assertIn('5,5',card['procedure']);self.assertIn('catalog-functions-verification.json',card['evidence'])

    def test_native_table_climb_and_walk_off_restore_actual_masks_before_cleanup(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['climbNativeOriginalFields'];up=e['climbNativeActuallyOnTable'];down=e['climbNativeActuallyWalkedOff'];self.assertTrue(up['fields']['Climbing/IsClimbing']);self.assertNotEqual(before['Climbing/DisabledFixtureMasks'],up['fields']['Climbing/DisabledFixtureMasks']);self.assertIsNone(up['fields']['Climbing/DoAfter']);self.assertIsNone(up['fields']['Climbing/NextTransition']);self.assertFalse(down['fields']['Climbing/IsClimbing']);self.assertEqual(before['Climbing/DisabledFixtureMasks'],down['fields']['Climbing/DisabledFixtureMasks']);self.assertLess(down['actor']['localY'],up['actor']['localY']-.5)
        self.assertEqual(before,e['climbNativeFinalFields']);self.assertTrue(p['owned']['climbNativePlainTable']['deletedAfterNativeClimb']);self.assertEqual('reconciled',p['cases']['climb_native_ordinary_table_self_verb_walk_off_masks_and_pose_cleanup']['status']);self.assertIn('Verb: Остановить движение',e['climbNativeActualStopMotionVerbs']);pose=e['climbNativeCanonicalPoseStable'];self.assertAlmostEqual(5.5,pose['localX'],delta=.05);self.assertAlmostEqual(7.5,pose['localY'],delta=.05);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['climbNativeFinalHealth'])
        for name,c in p['cases'].items():
            if name.startswith(('climb_native_','pull_native_')):self.assertFalse(any(r['op'].startswith('vv.write') for r in c['receipts']))

    def test_all_native_family_routes_have_scoped_evidence_without_promoting_variants(self):
        queue = read('family-route-queue.json')
        self.assertEqual(53, queue['routeCount'])
        self.assertEqual(53, queue['scopedVerifiedRouteCount'])
        self.assertEqual(0, queue['remainingRouteCount'])
        self.assertEqual('in_progress', queue['overallStatus'])
        for route in queue['routes']:
            self.assertEqual('verified_scoped_representative', route['status'])
            self.assertTrue(route['evidence'])
            self.assertFalse(route['allMatchingVariantsVerified'])

    def test_injection_and_reaction_include_actual_contents_and_damage(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertEqual(0, e['injectionAfter']['syringe']['Solution/Solution/Volume'])
        blood = e['injectionAfter']['patient']['Solution/Solution/Contents']
        self.assertEqual(5, next(r['Quantity'] for r in blood if r['ReagentId'] == 'Water'))
        drawn = e['patientBloodDrawn']['syringe']['Solution/Solution/Contents']
        blood = next(r for r in drawn if r['ReagentId'] == 'Blood')
        self.assertGreater(blood['Quantity'], 0)
        self.assertEqual('!type:DnaData', blood['data'][0]['$yamlTag'])
        self.assertEqual({'Inaprovaline': 10, 'Bicaridine': 10},
                         {r['ReagentId']: r['Quantity'] for r in e['mixedMedicine']['Solution/Solution/Contents']})
        self.assertLess(e['medWoundTreated']['Damageable/Damage/DamageDict[Blunt]'],
                        e['medWoundUntreatedStable']['Damageable/Damage/DamageDict[Blunt]'])

    def test_docking_and_undocking_have_bilateral_state_changes(self):
        e = read('catalog-functions-verification.json')['evidence']
        for side in ['dockA', 'dockB']:
            self.assertTrue(e['manualDockAfter'][side]['Docking/Docked'])
            self.assertIsNotNone(e['manualDockAfter'][side]['Docking/DockedWith'])
            self.assertFalse(e['manualUndockAfter'][side]['Docking/Docked'])
            self.assertIsNone(e['manualUndockAfter'][side]['Docking/DockedWith'])
            self.assertIsNone(e['manualUndockAfter'][side]['Docking/DockJointId'])
            self.assertEqual('Closed', e['manualUndockDoorsSettled'][side]['Door/State'])

    def test_extinguisher_controls_exclude_safety_and_natural_fade(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertTrue(e['closedSprayRefused']['fire']['Flammable/OnFire'])
        self.assertEqual(5, e['closedSprayRefused']['fire']['Flammable/FireStacks'])
        self.assertEqual(100, e['closedSprayRefused']['water']['Solution/Solution/Volume'])
        self.assertAlmostEqual(90.01, e['extinguisherActualDose']['Solution/Solution/Volume'])
        self.assertFalse(e['extinguishedTarget']['Flammable/OnFire'])
        self.assertFalse(e['extinguisherOff']['ItemToggle/Activated'])

    def test_rcd_demolition_refunds_and_label_removal_restores_name(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertEqual(41, e['rcdBeforeDeconstruct']['LimitedCharges/LastCharges'])
        self.assertEqual(44, e['rcdVerifiedRefund']['LimitedCharges/LastCharges'])
        self.assertEqual('Plating', e['rcdTileRestored']['tiles'][0]['id'])
        self.assertIsNone(e['rcdWallAfterDeconstruct']['MetaData/EntityName'])
        self.assertEqual('GM TEST LABEL', e['labelApplied']['Label/CurrentLabel'])
        self.assertIsNone(e['labelRemoved']['Label/CurrentLabel'])
        self.assertEqual(e['labelTargetBefore']['MetaData/EntityName'],
                         e['labelRemoved']['MetaData/EntityName'])

    def test_disposable_restraint_and_inactive_timer_have_distinct_effects(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertEqual(1, len(e['cableBrokenReplacement']))
        self.assertEqual('CablecuffsBroken', e['cableBrokenReplacement'][0]['prototype'])
        self.assertIsNone(e['cableOriginalGone']['MetaData/EntityName'])
        self.assertEqual(30, e['timerChoice30']['TimerTrigger/Delay'])
        self.assertEqual(10, e['timerChoiceRestored']['TimerTrigger/Delay'])
        self.assertTrue(e['flashlightActionOn']['clientPointLight'])
        self.assertFalse(e['flashlightHandOff']['clientPointLight'])

    def test_self_healing_uses_actual_targeted_part_and_consumable(self):
        e = read('catalog-functions-verification.json')['evidence']
        self.assertEqual(5, e['selfHeatStableReady']['Damageable/Damage/DamageDict[Heat]'])
        self.assertEqual(0, e['selfHeatHealed']['Damageable/Damage/DamageDict[Heat]'])
        self.assertLess(e['selfOintmentAfter']['Stack/Count'], e['selfUntreatedOintment']['Stack/Count'])

    def test_gas_action_and_valve_have_distinct_real_effects(self):
        e = read('catalog-functions-verification.json')['evidence']
        connected = e['internalsActionConnected']['tank']
        breathed = e['internalsActionBreathing']['tank']
        self.assertTrue(connected['GasTank/IsConnected'])
        self.assertFalse(connected['GasTank/IsValveOpen'])
        self.assertLess(breathed['GasTank/Air/TotalMoles'], connected['GasTank/Air/TotalMoles'])
        self.assertIsNone(e['internalsActionDisconnected']['body']['Internals/GasTankEntity'])
        self.assertTrue(e['nativeValveOpened']['GasTank/IsValveOpen'])
        self.assertFalse(e['nativeValveOpened']['GasTank/IsConnected'])
        self.assertLess(e['nativeValveOpened']['GasTank/Air/TotalMoles'], e['nativeValveBefore']['GasTank/Air/TotalMoles'])
        self.assertFalse(e['nativeValveClosed']['GasTank/IsValveOpen'])


    def test_handheld_radar_empty_negative_and_same_cell_positive_have_real_ui(self):
        e=read('catalog-functions-verification.json')['evidence']
        empty=e['massScannerNativeActualEmptyRefusal'];self.assertFalse(empty['fields']['ItemToggle/Activated']);self.assertFalse(empty['fields']['PowerCellDraw/Enabled']);self.assertFalse(any(c['type']=='RadarConsoleWindow' for c in empty['ui']['controls']))
        self.assertTrue(any(c['type']=='RadarConsoleWindow' for c in e['massScannerNativeActualRadarUi']['controls']))
        active=e['massScannerNativeActualActive'];self.assertTrue(active['ItemToggle/Activated']);self.assertTrue(active['PowerCellDraw/Enabled'])
        self.assertEqual([e['massScannerNativeActualRecoveredCell']['entity']],e['massScannerNativeActualCellInserted']['containers']['cell_slot'])

    def test_handheld_radar_real_close_and_eject_stop_draw_without_charge_writes(self):
        e=read('catalog-functions-verification.json')['evidence'];drain=e['massScannerNativeObservedActualDrain']
        self.assertGreater(drain['elapsedGameSeconds'],0);self.assertAlmostEqual(1.5,drain['joulesPerSecond'],places=4)
        for key in ['massScannerNativeActualOffAfterClose','massScannerNativeActualOffOnEject']:
            self.assertFalse(e[key]['ItemToggle/Activated']);self.assertFalse(e[key]['PowerCellDraw/Enabled'])
        self.assertEqual([],e['massScannerNativeActualCellEjected']['containers']['cell_slot']);self.assertEqual(0,e['massScannerNativeCellAfterEject']['Battery/ChargeRate'])
        self.assertFalse(any(c['type']=='RadarConsoleWindow' for c in e['massScannerNativeActualUiClosedOnEject']['controls']))
        self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['massScannerNativeFinalHealth'])

    def test_chair_reconciliation_preserves_known_collection_limit_and_native_offset(self):
        e=read('catalog-functions-verification.json')['evidence'];up=e['chairNativeOriginalSeatedReconciled'];down=e['chairNativeActualUnseated']
        self.assertEqual(str(up['buckle']['Buckle/BuckledTo']),up['actor']['parent']);self.assertAlmostEqual(-.05,up['actor']['localY'])
        self.assertIn('HashSet',up['strap']['Strap/BuckledEntities']);self.assertIsNone(down['buckle']['Buckle/BuckledTo']);self.assertEqual([],down['strap']['Strap/BuckledEntities']);self.assertEqual(down['actor']['grid'],down['actor']['parent'])

    def test_bodybag_negative_and_positive_have_same_stock_entry_range_and_actual_parent(self):
        e=read('catalog-functions-verification.json')['evidence'];negative=e['bodybagNativeActualStandingExcluded'];positive=e['bodybagNativeActualDownContained']
        self.assertTrue(negative['standing']['StandingState/Standing']);self.assertEqual([],negative['bag']['containers']['entity_storage']);self.assertEqual(negative['actor']['grid'],negative['actor']['parent'])
        self.assertFalse(e['bodybagNativeActuallyDown']['StandingState/Standing']);self.assertLessEqual(e['bodybagNativeDownInStockEntryRange']['distance'],.18)
        self.assertEqual([positive['actor']['entity']],positive['bag']['containers']['entity_storage']);self.assertEqual(positive['bag']['entity'],positive['actor']['parent']);self.assertFalse(positive['open']['EntityStorage/Open'])

    def test_bodybag_fixture_gravity_is_explicit_and_native_release_restores_original(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertIn('MovementIgnoreGravity',e['bodybagNativeExplicitGravityFixtureScope']);self.assertTrue(e['bodybagNativeOriginalWeightlessRestored']['GravityAffected/Weightless'])
        v=e['bodybagNativeActualReleased'];self.assertEqual([],v['bag']['containers']['entity_storage']);self.assertEqual(v['actor']['grid'],v['actor']['parent']);self.assertTrue(e['checkpoint284ActorFields']['StandingState/Standing']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['bodybagNativeFinalHealth'])

    def test_native_cpr_has_exact_healing_with_unchanged_paired_control(self):
        e=read('catalog-functions-verification.json')['evidence'];before=e['cprNativeImmediatelyBeforeAction'];after=e['cprNativeActualPatientRecovered']
        self.assertEqual(before['cprNativePatient'],before['cprNativeUntreatedControl']);self.assertEqual(before['cprNativeUntreatedControl'],after['cprNativeUntreatedControl']);self.assertEqual('Alive',after['cprNativePatient']['MobState/CurrentState']);self.assertAlmostEqual(6,before['cprNativePatient']['Damageable/TotalDamage']-after['cprNativePatient']['Damageable/TotalDamage'])
        self.assertEqual(-6,e['cprNativeHealingExactDict']['CPRTraining/CPRHealing/DamageDict[Asphyxiation]']);self.assertEqual(1,e['cprNativeObservedHealingDelta']['nativeVerbDispatches']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['cprNativeFinalOperatorHealth'])

    def test_native_cpr_strict_mouth_range_and_healthy_negative_are_preserved(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertEqual(1,e['cprNativeOriginalDistanceGuard']['maxFeedDistance']);self.assertIn('strict',e['cprNativeOriginalDistanceGuard']['comparison']);self.assertAlmostEqual(.7,e['cprNativeActualCloserDistance']['distance']);self.assertNotIn('InnateVerb: Провести реанимацию',e['cprNativeActualHealthyPatientVerbs']);self.assertIn('InnateVerb: Провести реанимацию',e['cprNativeActualCriticalVerbs'])
        self.assertEqual(e['cprNativeMatchedCriticalBeforeStability'],e['cprNativeMatchedCriticalStableUntreated']);self.assertEqual('Critical',e['cprNativeAfterOriginalVerbReadonly']['cprNativePatient']['MobState/CurrentState'])

    def test_revolver_six_native_cycles_wrap_without_consuming_lazy_ammo(self):
        e=read('catalog-functions-verification.json')['evidence'];rows=e['revolverNativeSixCycles'];self.assertEqual([1,2,3,4,5,0],[v['RevolverAmmoProvider/CurrentIndex'] for v in rows])
        for v in rows:self.assertEqual([True]*6,v['RevolverAmmoProvider/Chambers']);self.assertEqual([None]*6,v['RevolverAmmoProvider/AmmoSlots'])

    def test_revolver_three_planned_spins_preserve_ammo_and_allow_original_index(self):
        e=read('catalog-functions-verification.json')['evidence'];rows=e['revolverNativeThreePlannedSpins'];self.assertEqual(3,len(rows));indices=[v['RevolverAmmoProvider/CurrentIndex'] for v in rows];self.assertTrue(all(0<=i<6 for i in indices));self.assertTrue(any(i!=0 for i in indices))
        for v in rows:self.assertEqual([True]*6,v['RevolverAmmoProvider/Chambers']);self.assertEqual([None]*6,v['RevolverAmmoProvider/AmmoSlots'])

    def test_revolver_unload_materializes_six_unspent_and_reloads_same_single(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertEqual(6,len(e['revolverNativeSixPhysicalCartridges']));self.assertEqual([False]*6,list(e['revolverNativeSixUnspent'].values()));empty=e['revolverNativeActuallyEmpty'];self.assertEqual([None]*6,empty['RevolverAmmoProvider/Chambers']);self.assertTrue(all(empty[f'RevolverAmmoProvider/AmmoSlots[{i}]'] is None for i in range(6)))
        v=e['revolverNativeOneRoundReloaded'];self.assertEqual(1,len(v['gun']['containers']['revolver-ammo']));self.assertEqual(1,sum(v['fields'][f'RevolverAmmoProvider/AmmoSlots[{i}]'] is not None for i in range(6)));self.assertEqual(1,sum(c is True for c in v['fields']['RevolverAmmoProvider/Chambers']))

    def test_revolver_speedloader_preserves_round_matches_six_real_ids_and_cleans_eleven(self):
        e=read('catalog-functions-verification.json')['evidence'];v=e['revolverNativeActuallyFullAfterLoader'];self.assertEqual(1,v['loader']['BallisticAmmoProvider/UnspawnedCount']);self.assertEqual(6,len(v['gun']['containers']['revolver-ammo']));self.assertTrue(set(e['revolverNativeOneRoundReloaded']['gun']['containers']['revolver-ammo']).issubset(v['gun']['containers']['revolver-ammo']));self.assertEqual([True]*6,v['fields']['RevolverAmmoProvider/Chambers'])
        slots={v['fields'][f'RevolverAmmoProvider/AmmoSlots[{i}]'] for i in range(6)};self.assertEqual({int(r['uid']) for r in e['revolverNativeFullLoadedOwnership']},slots);self.assertEqual([False]*6,list(e['revolverNativeFullActualRoundsUnspent'].values()));self.assertEqual(11,len(e['revolverNativeActualAllOwnRoundsCleaned']));self.assertTrue(all(v is None for v in e['revolverNativeActualAllOwnRoundsCleaned'].values()));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['revolverNativeFinalHealth'])

    def test_native_jetpack_grid_rejects_despite_disabled_gravity_and_weightlessness(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertEqual(['True'],e['jetpackNativeGridGravityPresence']);self.assertEqual([False],list(e['jetpackNativeGridGravityEnabled'].values()));self.assertEqual(['False'],e['jetpackNativeGridActiveMarker']);v=e['jetpackNativeActualGridRefusal'];self.assertIsNone(v['pack']['Jetpack/JetpackUser']);self.assertIsNone(v['actor']['JetpackUser/Jetpack']);self.assertTrue(v['actor']['GravityAffected/Weightless']);self.assertEqual(e['jetpackNativeGridBeforeAction']['pack']['GasTank/Air/TotalMoles'],v['pack']['GasTank/Air/TotalMoles'])

    def test_native_jetpack_bidirectional_user_and_independent_idle_fuel_control(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];active=e['jetpackNativeActuallyActiveOffgrid'];self.assertEqual(p['owned']['clinicalOperator']['uid'],str(active['pack']['Jetpack/JetpackUser']));self.assertEqual(p['owned']['jetpackNativeBlue']['uid'],str(active['actor']['JetpackUser/Jetpack']));self.assertFalse(active['pack']['GasTank/IsConnected']);self.assertEqual(p['owned']['jetpackNativeOxygenSupply']['uid'],str(active['actor']['Internals/GasTankEntity']));self.assertLess(e['jetpackNativeActualIdleFuelUse']['pack']['GasTank/Air/TotalMoles'],active['pack']['GasTank/Air/TotalMoles']);self.assertEqual(e['jetpackNativeActuallyOffOffgrid']['pack']['GasTank/Air/TotalMoles'],e['jetpackNativeOffIdleFuelStable']['pack']['GasTank/Air/TotalMoles'])

    def test_complete_eva_set_preserves_unprotected_harm_and_protected_bounded_result(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertGreater(e['jetpackNativeAfterOffgridHealth']['Damageable/TotalDamage'],0);self.assertEqual(0,e['jetpackNativeActualPostReturnDamageTypes']['Damageable/Damage/DamageDict']['Asphyxiation']);self.assertFalse(e['jetpackProtectedCachedPressure']['Barotrauma/HasImmunity']);self.assertGreater(e['jetpackProtectedObservedDurationDistance']['flightDistance'],.03);self.assertEqual(0,e['jetpackProtectedActualFinalHealth']['Damageable/TotalDamage'])
        rows=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.eva.native.vacuum.protection'];self.assertEqual({'ClothingOuterHardsuitEVA','ClothingHeadHelmetEVA'},{r['id'] for r in rows});self.assertTrue(all(r['scope']=='exact_complete_eva_equipment_set_only' for r in rows))

    def test_native_jetpack_cleanup_restores_all_five_fixtures_and_free_actor(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertEqual(5,len(e['jetpackNativeActualAllFiveFixturesGone']));self.assertTrue(all(v is None for v in e['jetpackNativeActualAllFiveFixturesGone'].values()));v=e['jetpackNativeFinalFields'];self.assertEqual('Alive',v['MobState/CurrentState']);self.assertEqual(0,v['Damageable/TotalDamage']);self.assertIsNone(v['Internals/GasTankEntity']);self.assertIsNone(v['JetpackUser/Jetpack']);self.assertTrue(v['GravityAffected/Weightless']);self.assertIsNone(e['jetpackNativeSeparateSupplyActuallyDisconnected']['body']['Internals/GasTankEntity'])

    def test_native_magboots_on_off_changes_real_wearer_fields_and_component_lifecycle(self):
        e=read('catalog-functions-verification.json')['evidence'];on=e['magbootsNativeActuallyOn'];off=e['magbootsNativeActuallyOffRestored'];self.assertTrue(on['boots']['ItemToggle/Activated']);self.assertFalse(on['body']['MovedByPressure/Enabled']);self.assertFalse(on['body']['GravityAffected/Weightless']);self.assertEqual(.8,on['body']['MovementSpeedModifier/WalkSpeedModifier']);self.assertEqual(.8,on['body']['MovementSpeedModifier/SprintSpeedModifier']);self.assertEqual(['True'],e['magbootsNativeActualNoSlipOn']);self.assertEqual(['False'],e['magbootsNativeActualNoSlipOff']);self.assertEqual(e['magbootsNativeOriginalBodyFields'],off['body'])

    def test_native_active_magboots_removal_restores_wearer_while_held_item_stays_active(self):
        e=read('catalog-functions-verification.json')['evidence'];v=e['magbootsNativeHeldStateAfterUnequip'];self.assertTrue(v['state']['boots']['ItemToggle/Activated']);self.assertEqual(['True'],v['noSlip']);self.assertEqual(e['magbootsNativeOriginalBodyFields'],v['state']['body']);a=e['magbootsNativeActualActiveRemovedToHand'];self.assertEqual([],a['containers']['shoes']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['magbootsNativeFinalHealth']);self.assertIsNone(e['checkpoint296MagbootsGone']['MetaData/NetEntity'])

    def test_magboots_marker_lifecycle_does_not_promote_unperformed_slip_protection(self):
        q=read('catalog-function-queue.json');row=next(r for r in q['components'] if r['component']=='NoSlip');self.assertNotIn('item.magboots.native.toggle.worn',row.get('testedRecipeIds',[]));cards={r['id']:r for r in read('recipes.json')};self.assertIn('SlipEvent',cards['item.magboots.native.toggle.worn']['scope']);self.assertTrue(read('catalog-functions-verification.json')['evidence']['checkpoint296ActorFields']['GravityAffected/Weightless'])

    def test_real_stock_peel_control_creates_knockdown_and_stamina_without_result_writes(self):
        e=read('catalog-functions-verification.json')['evidence'];v=e['slipNativeActualControlKnockdown']['fields'];self.assertFalse(v['StandingState/Standing']);self.assertIsNotNone(v['KnockedDown/NextUpdate']);self.assertEqual(25,v['Stamina/StaminaDamage']);self.assertEqual(0,v['Damageable/TotalDamage']);self.assertEqual(['True'],e['slipNativeControlRealKnockedMarker']);self.assertEqual(['False'],e['slipNativeControlBootsNoSlipRemoved']);self.assertIn('control preparation',e['slipNativeControlPreparationScope']);self.assertTrue(e['slipNativeControlAutoStood']['StandingState/Standing'])

    def test_native_restored_noslip_blocks_matched_stock_peel_after_actual_lane_crossing(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertEqual(e['slipNativeStockPeel'],e['slipNativeProtectedPeelStock']);self.assertEqual(['True'],e['slipNativeProtectedStockNoSlipRestored']);self.assertGreaterEqual(len(e['slipNativeProtectedWalkSamples']),2)
        for row in e['slipNativeProtectedWalkSamples']:self.assertTrue(row['fields']['StandingState/Standing']);self.assertIsNone(row['fields']['KnockedDown/NextUpdate'])
        v=e['slipNativeProtectedActualCrossedWithoutFall'];self.assertLess(v['actor']['localY'],e['slipNativeProtectedBeforeWalk']['peel']['localY']-.3);self.assertEqual(['False'],e['slipNativeProtectedRealKnockMarker']);self.assertEqual(0,v['fields']['Damageable/TotalDamage']);self.assertTrue(all(v is None for v in e['checkpoint298AllSlipFixturesGone'].values()));self.assertEqual(0,e['slipNativeFinalFields']['Stamina/StaminaDamage'])

    def test_native_holosign_creation_has_actual_snapped_anchor_and_exact_stock_payment(self):
        e=read('catalog-functions-verification.json')['evidence'];before=e['holosignNativeBeforePlace'];actual=e['holosignNativeActuallyPlaced'];self.assertEqual('HolosignWetFloor',actual['entity']['prototype']);self.assertTrue(actual['fields']['Transform/Anchored']);self.assertEqual((6.5,8.5),(actual['entity']['localX'],actual['entity']['localY']));self.assertEqual(50,before['battery']['Battery/LastCharge']-actual['battery']['Battery/LastCharge']);self.assertEqual(0,actual['battery']['Battery/ChargeRate'])

    def test_native_holosign_duplicate_range_and_missing_cell_refusals_preserve_charge(self):
        e=read('catalog-functions-verification.json')['evidence'];placed=e['holosignNativeActuallyPlaced'];expected={v['entity'] for v in e['holosignNativeBeforePlace']['signs']}|{placed['entity']['entity']}
        for key in ['holosignNativeDuplicateRejected','holosignNativeFarRejected']:
            self.assertEqual(expected,{v['entity'] for v in e[key]['signs']});self.assertEqual(placed['battery'],e[key]['battery'])
        no=e['holosignNativeActualNoCellRefusal'];before=e['holosignNativeBeforeNoCell'];self.assertEqual([] ,no['projector']['containers']['cell_slot']);self.assertEqual(before['battery'],no['battery']);self.assertEqual({v['entity'] for v in before['signs']},{v['entity'] for v in no['signs']})

    def test_native_holosign_same_cell_reinsertion_restores_real_projection(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];cell=p['owned']['holosignNativeCell']['net'];self.assertTrue(any(v==[cell] for k,v in e['holosignNativeHandsAfterEject']['containers'].items() if k.endswith(' hand')));self.assertEqual([cell],e['holosignNativeSameCellActuallyReinserted']['containers']['cell_slot']);self.assertEqual(50,e['holosignNativeBeforeNoCell']['battery']['Battery/LastCharge']-e['holosignNativeSameCellPositive']['battery']['Battery/LastCharge']);self.assertEqual('HolosignWetFloor',e['holosignNativeSameCellPositive']['entity']['prototype'])

    def test_existing_holosign_projector_configuration_is_explicit_and_native_payment_verified(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertIn('explicit input preparation',e['holosignNativeExplicitConfigurationScope']);self.assertEqual({'HolosignProjector/SignProto':'HolosignForcefield','HolosignProjector/ChargeUse':20},e['holosignNativeConfiguredReadback']);self.assertEqual('HolosignForcefield',e['holosignNativeConfiguredActuallyCreated']['entity']['prototype']);self.assertEqual(20,e['holosignNativeBatteryBeforeConfiguredUse']['Battery/LastCharge']-e['holosignNativeConfiguredActuallyCreated']['battery']['Battery/LastCharge']);self.assertEqual(e['holosignNativeOriginalBeforeConfiguration'],e['holosignNativeOriginalConfigurationRestored'])

    def test_holosign_stock_expiry_is_observed_before_separate_cleanup(self):
        e=read('catalog-functions-verification.json')['evidence'];self.assertGreater(e['holosignNativeActuallyPlaced']['fields']['TimedDespawn/Lifetime'],80);self.assertGreater(e['holosignNativeBothStockSignsCurrentPresence']['holosignNativeSecondSign']['TimedDespawn/Lifetime'],0)
        for row in e['holosignNativeBothStockSignsNaturallyExpired'].values():self.assertIsNone(row['MetaData/NetEntity']);self.assertIsNone(row['TimedDespawn/Lifetime'])
        self.assertIn('before any output cleanup',e['holosignNativeExpiryScope']);self.assertEqual(5,len(e['holosignNativeAllBaselineFixturesGone']));self.assertTrue(all(v is None for v in e['holosignNativeAllBaselineFixturesGone'].values()));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['holosignNativeFinalHealth'])

    def test_nine_holosign_variants_have_per_item_effect_cost_anchor_and_cleanup(self):
        e=read('catalog-functions-verification.json')['evidence'];m=e['holosignNativeVariantMatrix'];self.assertEqual(9,m['candidateCount']);self.assertEqual(9,len(m['rows']));self.assertEqual(9,len({r['id'] for r in m['rows']}));self.assertNotIn('HoloprojectorBorg',{r['id'] for r in m['rows']});filled=[r for r in m['rows'] if r['batteryBefore'] is not None];empty=[r for r in m['rows'] if r['batteryBefore'] is None];self.assertEqual((5,4),(len(filled),len(empty)))
        for r in filled:
            self.assertEqual(r['actualFields']['HolosignProjector/SignProto'],r['actualOutput']['entity']['prototype']);self.assertEqual(r['actualFields']['HolosignProjector/AnchorOnSpawn'],r['actualOutput']['fields']['Transform/Anchored']);self.assertEqual(r['actualFields']['HolosignProjector/ChargeUse'],r['batteryBefore']['Battery/LastCharge']-r['batteryAfter']['Battery/LastCharge'])
        for r in empty:self.assertEqual([],r['actualOutput']['slot'])
        for r in m['rows']:self.assertTrue(all(v is None for v in r['exactFixturesGone'].values()))
        records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId'] in ['item.holoprojector.native.variants.filled','item.holoprojector.native.variants.empty']];self.assertEqual({r['id'] for r in m['rows']},{r['id'] for r in records});self.assertEqual(9,len(records));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['holosignNativeMatrixFinalHealth'])

    def test_all_eight_multipletools_really_cycle_modes_sounds_prying_and_visible_status(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];m=e['multipleToolNativeMatrix'];self.assertEqual(8,m['candidateCount']);self.assertEqual(8,len(m['rows']));self.assertEqual(8,len({r['id'] for r in m['rows']}))
        for row in m['rows']:
            entries=row['entries'];base=row['before']['MultipleTool/CurrentEntry'];self.assertEqual(len(entries),len(row['states']));self.assertEqual([(base+i+1)%len(entries) for i in range(len(entries))],[v['fields']['MultipleTool/CurrentEntry'] for v in row['states']]);self.assertEqual(row['before'],row['states'][-1]['fields']);self.assertIsNone(row['exactFixtureGone']['MetaData/NetEntity'])
            for value in row['states']:
                fields=value['fields'];entry=entries[fields['MultipleTool/CurrentEntry']];self.assertEqual(set(entry['behavior']),set(fields['Tool/Qualities']));self.assertTrue(any(c['text']==fields['MultipleTool/CurrentQualityName'] for c in value['actualStatusControls']))
                if fields['Prying/Enabled'] is not None:self.assertEqual('Prying' in entry['behavior'],fields['Prying/Enabled'])
                if entry.get('useSound') is None:self.assertIsNone(fields['Tool/UseSound'])
        records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.multipletool.native.cycle'];self.assertEqual({r['id'] for r in m['rows']},{r['id'] for r in records});self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['multipleToolNativeFinalHealth'])

    def test_original_jaws_cooldown_refusal_is_reconciled_without_silent_replay(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];old=p['cases']['multiple_tool_native_all_eight_exact_variants_complete_cycles_and_cleanup'];self.assertEqual('reconciled',old['status']);self.assertIn('no wrap observed',old['reconciliation']);self.assertEqual('1b73ebf8fed74c9c99fe59ccd431bdd4',e['multipleToolNativeJawsOriginalWrapOperation']['id']);self.assertEqual(1,e['multipleToolNativeJawsCurrentAfterOriginalWrap']['fields']['MultipleTool/CurrentEntry']);self.assertEqual(1,e['multipleToolNativeJawsCurrentAfterOriginalWrap']['fields']['UseDelay/Delays[default]/Length']);self.assertGreaterEqual(e['multipleNativeCooldown_JawsOfLife_0']['waitedSinceReadSeconds'],1)

    def test_real_magnetic_pickup_filters_and_corrected_off_control_have_actual_parents(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];v=e['magnetNativeActualAllowedInserted'];self.assertTrue(v['fields']['ItemToggle/Activated']);self.assertEqual('on',v['fields']['Item/HeldPrefix']);self.assertEqual(p['owned']['magnetNativeBag']['net'],v['allowed']['parent']);self.assertEqual([],e['magnetNativeActuallyOffDidNotCollect']['bag']['containers']['storagebase']);negative=e['magnetNativeWrongAndFarActuallyExcluded'];self.assertEqual(p['grid'],negative['wrong']['parent']);self.assertEqual(p['grid'],negative['far']['parent']);self.assertEqual(e['magnetNativeCorrectedBeforeOffInterval'],e['magnetNativeCorrectedActualOffInterval']);self.assertFalse(e['magnetNativeCorrectedActualOffInterval']['fields']['ItemToggle/Activated']);self.assertEqual(p['grid'],e['magnetNativeCorrectedActualOffInterval']['incomingEntity']['parent'])

    def test_magnetic_merge_uses_fresh_actual_quantities_and_preserves_prior_uncertainty(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['magnetNativeCorrectedBeforeOffInterval'];after=e['magnetNativeActualBaselinedMerge'];self.assertEqual(2,before['stored']['Stack/Count']);self.assertEqual(1,before['incoming']['Stack/Count']);self.assertEqual(3,after['stored']['Stack/Count']);self.assertIsNone(after['incoming']['MetaData/NetEntity']);self.assertEqual(before['bag']['containers'],after['bag']['containers']);self.assertIn('attribution remains unresolved',e['magnetNativeQuantityScope']);self.assertEqual('reconciled',p['cases']['magnet_pickup_native_off_on_filters_range_and_second_off_control']['status']);self.assertTrue(all(v is None for v in e['magnetNativeBaselineAllFixturesGone'].values()));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['magnetNativeBaselineFinalHealth'])
        self.assertIn('first read only after nativeoff and second-stack placement',e['magnetNativeQuantityScope']);card=next(r for r in read('recipes.json') if r['id']=='item.magnet.native.off.control');self.assertNotIn('во включённом состоянии',card['scope'])

    def test_seven_other_bags_distinguish_native_auto_and_missing_toggle_manual_storage(self):
        e=read('catalog-functions-verification.json')['evidence'];m=e['magnetNativeVariantMatrix'];self.assertEqual(7,m['candidateCount']);self.assertEqual(7,len(m['rows']));positives=[r for r in m['rows'] if r['autoNegative'] is None];missing=[r for r in m['rows'] if r['autoNegative'] is not None];self.assertEqual((5,2),(len(positives),len(missing)));self.assertEqual({'MaterialBag','XenoborgMaterialBag'},{r['id'] for r in missing})
        for r in positives:self.assertEqual(['True'],r['togglePresent']);self.assertTrue(r['actualPositive']['fields']['ItemToggle/Activated']);self.assertFalse(r['nativeOff']['ItemToggle/Activated'])
        for r in missing:self.assertEqual(['False'],r['togglePresent']);self.assertEqual(['False'],r['autoNegative']['togglePresent']);self.assertEqual([],r['autoNegative']['bag']['containers']['storagebase']);self.assertEqual(r['stock']['count'],r['autoNegative']['count']);self.assertEqual(r['stock']['count'],r['actualPositive']['count'])
        for r in m['rows']:self.assertTrue(all(v is None for v in r['exactFixturesGone'].values()))
        records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId'] in ['item.magnet.native.variants.pickup','item.magnet.native.missing.toggle.manual']];self.assertEqual({r['id'] for r in m['rows']},{r['id'] for r in records});self.assertEqual(7,len(records));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['magnetNativeMatrixFinalHealth'])

    def test_generic_pointer_wrong_nonitem_and_real_item_link_use_indexed_server_identity(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];before=e['pinpointerNativeGenericStock']['fields'];self.assertEqual(before,e['pinpointerNativeWrongNonItemActuallyRejected']);self.assertEqual([],before['Pinpointer/Targets']);v=e['pinpointerNativeActuallyLinkedFirstItem'];self.assertEqual(p['owned']['pinpointerNativePaper']['uid'],str(v['Pinpointer/Targets[0]']));self.assertIsNone(v['Pinpointer/Targets[1]']);self.assertFalse(v['Pinpointer/IsActive']);self.assertEqual(e['pinpointerNativeGenericStock']['paper']['name'],v['Pinpointer/TargetName']);self.assertIn('List',v['Pinpointer/Targets'])

    def test_active_pointer_refuses_retarget_without_use_delay_and_off_keeps_cached_distance(self):
        e=read('catalog-functions-verification.json')['evidence'];on=e['pinpointerNativeActuallyOnFirstTarget'];rejected=e['pinpointerNativeActiveRetargetActuallyRejected'];self.assertEqual(on,rejected);self.assertEqual(['False'],e['pinpointerNativeNoUseDelayProbe']['serverPresence']);self.assertTrue(e['pinpointerNativeNoUseDelayProbe']['originalSnapshotAlsoLacksComponent']);self.assertIsNone(e['pinpointerNativeNoDelayProbeActuallyCleaned']['MetaData/NetEntity']);off=e['pinpointerNativeActuallyOffBeforeRetarget'];self.assertFalse(off['Pinpointer/IsActive']);self.assertTrue(off['Pinpointer/HasTarget']);self.assertEqual('Close',off['Pinpointer/DistanceToTarget']);self.assertEqual(on['Pinpointer/Targets[0]'],off['Pinpointer/Targets[0]']);new=e['pinpointerNativeRetargetedActualNewDirection'];self.assertNotEqual(on['Pinpointer/Targets[0]'],new['Pinpointer/Targets[0]']);self.assertNotEqual(on['Pinpointer/ArrowAngle'],new['Pinpointer/ArrowAngle']);self.assertTrue(new['Pinpointer/IsActive'])

    def test_pointer_all_four_range_classes_keep_same_target_and_actor_still(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];m=e['pinpointerNativeRangeMatrix'];self.assertEqual(['Reached','Close','Medium','Far'],[v['actual']['pointer']['Pinpointer/DistanceToTarget'] for v in m['rows']]);self.assertIn('tpto',m['scope']);a=e['pinpointerNativeStoppedRangeActor']
        for r in m['rows']:
            f=r['actual']['pointer'];self.assertEqual((1,8,16),(f['Pinpointer/ReachedDistance'],f['Pinpointer/CloseDistance'],f['Pinpointer/MediumDistance']));self.assertEqual(p['owned']['pinpointerNativeCrowbar']['uid'],str(f['Pinpointer/Targets[0]']));self.assertEqual(a['parent'],r['actual']['actor']['parent']);self.assertAlmostEqual(a['localX'],r['actual']['actor']['localX'],places=2);self.assertAlmostEqual(a['localY'],r['actual']['actor']['localY'],places=2)

    def test_pointer_target_loss_preserves_cached_name_but_live_rebind_recovers_before_cleanup(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];lost=e['pinpointerNativeActuallyLostTarget'];self.assertTrue(lost['Pinpointer/IsActive']);self.assertFalse(lost['Pinpointer/HasTarget']);self.assertEqual('Unknown',lost['Pinpointer/DistanceToTarget']);self.assertEqual(e['pinpointerNativeBeforeActualTargetLoss']['Pinpointer/TargetName'],lost['Pinpointer/TargetName']);self.assertIsNone(e['pinpointerNativeExactTargetActuallyGone']['MetaData/NetEntity']);new=e['pinpointerNativeActuallyRecoveredAfterLoss'];self.assertEqual(p['owned']['pinpointerNativePaper']['uid'],str(new['Pinpointer/Targets[0]']));self.assertTrue(new['Pinpointer/HasTarget']);self.assertEqual('Close',new['Pinpointer/DistanceToTarget']);self.assertEqual(7,len(e['pinpointerNativeAllSevenFixturesGone']));self.assertTrue(all(v is None for v in e['pinpointerNativeAllSevenFixturesGone'].values()));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['pinpointerNativeGenericFinalHealth'])

    def test_two_unrestricted_pointers_link_same_ordinary_nonitem_human_and_clean(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];m=e['pinpointerNativeHumanMatrix'];self.assertEqual(2,m['candidateCount']);self.assertEqual({'PinpointerUniversal','PinpointerContractor'},{r['id'] for r in m['rows']});self.assertEqual(['False'],e['pinpointerNativeGuestStock']['itemPresence'])
        for r in m['rows']:
            self.assertEqual(p['owned']['pinpointerNativeGuest']['uid'],str(r['linked']['Pinpointer/Targets[0]']));self.assertIsNone(r['linked']['Pinpointer/Targets[1]']);self.assertTrue(r['on']['Pinpointer/HasTarget']);self.assertEqual('Close',r['on']['Pinpointer/DistanceToTarget']);self.assertFalse(r['off']['Pinpointer/IsActive']);self.assertIsNone(r['exactFixtureGone']['MetaData/NetEntity'])
        self.assertEqual(e['pinpointerNativeGuestStock']['health'],e['pinpointerNativeGuestAfterBothLinks']);self.assertIsNone(e['pinpointerNativeGuestActuallyCleaned']['MetaData/NetEntity']);records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.pinpointer.native.variants.human'];self.assertEqual(2,len(records));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['pinpointerNativeHumanFinalOperatorHealth'])

    def test_two_automatic_disk_pointers_find_exact_two_and_change_nearest_without_list_writes(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];m=e['pinpointerNativeAutoMatrix'];self.assertEqual(2,m['candidateCount']);self.assertEqual({'PinpointerNuclear','PinpointerSyndicateNuclear'},{r['id'] for r in m['rows']});targets={p['owned'][k]['uid'] for k in ['pinpointerAutoNearDisk','pinpointerAutoOtherDisk']}
        for r in m['rows']:
            on=r['on'];new=r['actualNearestSwitch']['pointer'];self.assertFalse(r['before']['Pinpointer/CanRetarget']);self.assertEqual(targets,{str(on['Pinpointer/Targets[0]']),str(on['Pinpointer/Targets[1]'])});self.assertIsNone(on['Pinpointer/Targets[2]']);self.assertEqual('Reached',on['Pinpointer/DistanceToTarget']);self.assertEqual(targets,{str(new['Pinpointer/Targets[0]']),str(new['Pinpointer/Targets[1]'])});self.assertEqual('Close',new['Pinpointer/DistanceToTarget']);self.assertEqual(r['nearTargetsBeforeMove']['other'],r['actualNearestSwitch']['other']);self.assertFalse(r['off']['Pinpointer/IsActive']);self.assertIsNone(r['exactFixtureGone']['MetaData/NetEntity'])
        self.assertTrue(all(v is None for v in e['pinpointerNativeAutoAllTargetsMarkersGone'].values()));records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.pinpointer.native.automatic.disk'];self.assertEqual(2,len(records));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['pinpointerNativeAutoFinalHealth'])

    def test_all_twenty_energy_consumers_use_actual_hand_wield_or_world_activation_routes(self):
        e=read('catalog-functions-verification.json')['evidence'];m=e['energyNativeActivationMatrix'];self.assertEqual(20,m['candidateCount']);self.assertEqual(20,len(m['rows']));self.assertEqual(20,len({r['id'] for r in m['rows']}));self.assertEqual(4,sum(r['id'].startswith('MarkerBeacon') for r in m['rows']));self.assertEqual(3,sum(r['method']=='native_wield_unwield' for r in m['rows']))
        for r in m['rows']:
            before=r['before']['server'];first=r['first']['server'];restored=r['restored']['server'];self.assertEqual(not before['ItemToggle/Activated'],first['ItemToggle/Activated']);self.assertEqual(before,restored);self.assertIsNone(r['exactFixtureGone']['MetaData/NetEntity'])
        dagger=next(r for r in m['rows'] if r['id']=='EnergyDagger');self.assertEqual('native_hand_activation_verb',dagger['method']);loud=next(r for r in m['rows'] if r['id']=='EnergyDaggerLoud');self.assertEqual('native_hand_use',loud['method']);records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.energysword.native.toggle.variants'];self.assertEqual(20,len(records));self.assertEqual({r['id'] for r in m['rows']},{r['id'] for r in records});self.assertTrue(all(any(r['nativeActivationMethod'] in c for c in r['checks']) for r in records));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['energyNativeActivationMatrixFinalHealth'])

    def test_energy_palette_eighteen_real_confirmations_preserve_activation_damage_and_preview_owner(self):
        e=read('catalog-functions-verification.json')['evidence'];m=e['energyNativePaletteMatrix'];rows=[r for r in m['rows'] if r['expectedUi']];self.assertEqual(18,len(rows));self.assertEqual(20,len(m['rows']));self.assertTrue(any(c['type']=='EsColorPicker' for c in e['energyNativeActuallyOpenedColorUi']['controls']));self.assertEqual(e['energyNativeBeforePaletteActualOwner'],e['energyNativeActualOwnerStillUnchangedBeforeConfirm'])
        for r in rows:
            before=r['before']['server'];pre=r['actualBeforeConfirm']['server'];after=r['actualAfterConfirm']['server'];self.assertEqual(before,pre);self.assertNotEqual(before['EnergySword/ActivatedColor'],r['target']);self.assertEqual(r['target'],after['EnergySword/ActivatedColor']);self.assertFalse(after['EnergySword/Hacked']);self.assertEqual(before['ItemToggle/Activated'],after['ItemToggle/Activated']);self.assertEqual(before['MeleeWeapon/Damage/DamageDict'],after['MeleeWeapon/Damage/DamageDict']);self.assertEqual(r['target'],r['actualAfterConfirm']['client']['PointLight/Color']);self.assertIsNone(r['exactFixtureGone']['MetaData/NetEntity'])
        records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.energysword.native.palette.static'];self.assertEqual({r['id'] for r in rows},{r['id'] for r in records});self.assertEqual(18,len(records))

    def test_two_energy_palette_negatives_have_actual_absent_ui_and_unchanged_owner(self):
        e=read('catalog-functions-verification.json')['evidence'];rows=[r for r in e['energyNativePaletteMatrix']['rows'] if not r['expectedUi']];self.assertEqual({'BananiumSword','ToySword'},{r['id'] for r in rows})
        for r in rows:
            self.assertEqual(['False'],r['negative']['serverUserInterfacePresent']);self.assertFalse(any(c['type']=='EsColorPicker' for c in r['negative']['ui']['controls']));self.assertEqual(r['before'],r['actualAfterConfirm']);self.assertIsNone(r['exactFixtureGone']['MetaData/NetEntity'])
        records=[r for r in read('catalog-functions-cases.json')['cases'] if r['recipeId']=='item.energysword.native.palette.missing.ui'];self.assertEqual(2,len(records));self.assertIsNone(e['energyNativePaletteMatrixToolGone']['MetaData/NetEntity']);self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0},e['energyNativePaletteMatrixFinalHealth'])

    def test_energy_rgb_preview_is_separate_from_real_controller_and_actual_client_color_cycle(self):
        e=read('catalog-functions-verification.json')['evidence'];p=e['energyNativeActualOwnerUnchangedByRgbPreview'];self.assertFalse(p['state']['server']['EnergySword/Hacked']);self.assertEqual(['False'],p['controller']);self.assertTrue(e['energyNativeActualRgbConfirmed']['server']['EnergySword/Hacked']);self.assertEqual(['True'],e['energyNativeActualServerRgbControllerAdded']);samples=e['energyNativeActualRgbClientColorSamples'];self.assertEqual(3,len(samples));self.assertGreaterEqual(len({r['state']['client']['PointLight/Color'] for r in samples}),2);self.assertEqual(1,len({r['state']['server']['EnergySword/ActivatedColor'] for r in samples}));self.assertTrue(e['energyNativeRgbStillOnBeforeOffConfirm']['server']['EnergySword/Hacked']);self.assertFalse(e['energyNativeActualRgbDisabledAndStaticSelected']['server']['EnergySword/Hacked']);self.assertEqual(['False'],e['energyNativeActualServerRgbControllerRemoved']);self.assertEqual('#FF00FFFF',e['energyNativeActualStaticRecoveryAfterRgb']['client']['PointLight/Color']);self.assertEqual('#FF00FFFF',e['energyNativeRecoveredStaticColorStable']['client']['PointLight/Color'])

    def test_quiet_dagger_original_input_gate_is_proven_by_single_flag_aba_and_original_receipts(self):
        p=read('catalog-functions-verification.json');e=p['evidence'];self.assertEqual('93db54f33d0d4716a540b9788b63f59d',e['energyNativeDaggerOriginalActivationOperation']['id']);self.assertFalse(e['energyNativeDaggerCurrentAfterOriginalOn']['state']['server']['ItemToggle/Activated']);self.assertTrue(e['energyNativeDaggerActualLockAndInputFlags']['EmitSoundOnUse/Handle']);self.assertFalse(e['energyNativeDaggerActualLockAndInputFlags']['Lock/Locked']);before=e['energyNativeDaggerOriginalBeforeRecovered']['before'];self.assertEqual(before,e['energyNativeDaggerActuallyRestoredByVerb']);self.assertTrue(e['energyNativeDaggerActuallyActivatedByVerb']['server']['ItemToggle/Activated']);self.assertFalse(e['energyNativeDaggerPreparedHandleFalse']['EmitSoundOnUse/Handle']);self.assertTrue(e['energyNativeDaggerActualPreparedZOn']['server']['ItemToggle/Activated']);self.assertEqual(before,e['energyNativeDaggerActualPreparedZOff']);self.assertTrue(e['energyNativeDaggerOriginalHandleTrueRestored']['EmitSoundOnUse/Handle']);self.assertEqual(before,e['energyNativeDaggerRestoredStockZAgainRejected']);self.assertEqual('reconciled',p['cases']['energy_dagger_native_activation_verb_and_explicit_handled_use_aba_control']['status']);self.assertEqual('reconciled',p['cases']['energy_component_native_all_twenty_exact_activation_variants_and_cleanup']['status']);self.assertIsNone(e['energyNativeDaggerExactControlledFixtureGone']['MetaData/NetEntity'])

    def test_energy_prepared_control_writes_only_input_flag_and_completed_cards_are_consolidated(self):
        p=read('catalog-functions-verification.json');root=HERE.parents[2];source=next(s for s in p['sources'] if Path(s['path']).stem=='energy_dagger_native_activation_verb_and_explicit_handled_use_aba_control');events=[json.loads(line) for line in (root/source['path']).read_text(encoding='utf8').splitlines()];writes=[item for e in events if e['event']=='mcp_request' and e.get('tool')=='gm_action' and e['arguments']['operation']=='vv.writeMany' for item in e['arguments']['arguments']['items']];self.assertEqual(2,len(writes));self.assertTrue(all(w['path'].endswith('/EmitSoundOnUse/Handle') for w in writes));self.assertEqual(['false','true'],[w['value'] for w in writes]);self.assertFalse(any(r['id']=='item.energysword.native.cutlass.toggle' for r in read('recipes.json')));self.assertEqual([],p['cases']['energy_cutlass_native_on_off_actual_damage_configuration_and_client_light']['recipeIds']);self.assertEqual([],p['cases']['energy_cutlass_native_hex_preview_owner_unchanged_confirm_and_actual_colored_activation']['recipeIds'])
        e=p['evidence'];self.assertEqual(e['energyNativeCancelActualOwnerBefore'],e['energyNativeCancelActualOwnerAfterClose']);self.assertEqual(e['energyNativeCancelActualOwnerBefore'],e['energyNativeCancelPreviewDidNotMutateOwner']['state']);self.assertEqual(['False'],e['energyNativeCancelPreviewDidNotMutateOwner']['controller']);self.assertEqual(43,len(e['energyNativeAllFortyThreeOwnedServerFixturesGone']));self.assertTrue(all(v is None for v in e['energyNativeAllFortyThreeOwnedServerFixturesGone'].values()));self.assertEqual({'MobState/CurrentState':'Alive','Damageable/TotalDamage':0,'StandingState/Standing':True,'Stamina/StaminaDamage':0,'CombatMode/IsInCombatMode':False},e['energyNativeFinalActorFields']);prefix=e['energyNativeCompletedActivationPrefixBeforeResume'];self.assertEqual('reconstructed_prefix_summary_not_original_immutable_snapshot',prefix['status']);self.assertEqual(5,prefix['completedCountBeforeResume']);self.assertEqual(5,len(prefix['completedIds']))

if __name__ == '__main__':
    unittest.main()
