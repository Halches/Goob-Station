"""Native power/APC/light trials, restricted to the prepared private server12415.

Never bypass NeedsPower or assign Powered/CurrentLit. Unknown operations stop the
shared arena until explicit reconciliation. Evidence is session-scoped.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import yaml

from catalog_preflight import spawn_batch, delete_owned, require_test_context
from item_behavior_trials import Journal, JournaledClient, Trial, require, wait_for, pending_cases
from repair_room import native

ROOT = Path(__file__).resolve().parents[3]
CASES = ('apc-breaker','source-restore','battery-backup','cable-repair','consumer-disable',
         'bulb-remove','bulb-replace','light-tune','light-switch')


def appearance_state(raw):
    # Native appearance YAML contains explicit enum/type tags. Inspect syntax
    # nodes, never construct arbitrary tagged objects with an unsafe loader.
    node=yaml.compose(raw)
    if not isinstance(node,yaml.MappingNode):raise ValueError('Appearance mapping unavailable')
    values=[v.value for k,v in node.value if k.value=='enum.PoweredLightVisuals.BulbState'
            and isinstance(v,yaml.ScalarNode)]
    if len(values)!=1:raise ValueError('Unique actual bulb appearance unavailable')
    return values[0]


def validate_light(state, lit):
    if any(state.get(k) is not lit for k in ('lit','lightEnabled','clientLightEnabled')):
        raise ValueError('Actual server/client light states disagree')
    if lit and state.get('powered') is not True:
        raise ValueError('Requested On or load does not prove supplied light')


def validate_battery_flow(before, after, direction):
    if (after-before if direction == 'charge' else before-after) < 5:
        raise ValueError('No real battery energy flow in requested direction')


def validate_unlit_fixture(state, control, visual):
    validate_light(state,False);validate_light(control,True)
    if state.get('load')!=0 or state.get('visual')!=visual or state.get('clientVisual')!=visual:
        raise ValueError('Exact empty/broken state plus independently supplied control required')


def pending_power_cases(events, requested, session):
    case_sessions, scoped = {}, []
    for row in events:
        if row.get('event') == 'case_started': case_sessions[row.get('case')] = row.get('session')
        if case_sessions.get(row.get('case')) == session: scoped.append(row)
    pending_cases(scoped, ['power-'+s+':APCBasic' for s in CASES])
    return pending_cases(scoped, requested)


class PowerTrial(Trial):
    def __init__(self, client, scenario, fixture):
        super().__init__(client,'power-'+scenario,'APCBasic',{})
        self.scenario, self.fixture = scenario, fixture

    def move(self, x=5.5, y=3.5):
        self.client.call('vv.write',path=f'/entity/{self.actor_uid}/Transform/WorldPosition',value=f'{x},{y}')
        wait_for(lambda:self.position(self.client.call('entity',entity=self.actor)),
                 lambda p:abs(p['worldX']-x)<.05 and abs(p['worldY']-y)<.05,'Fixture actor move failed')

    def own(self, key, net, uid):
        self.owned[key], self.nets[key] = str(uid), str(net)
        self.client.journal.write('owned',case=self.client.case,entities=self.owned,netEntities=self.nets,originalActor=self.original_actor)

    def place(self, prototype, specs, anchored=True):
        before={e['entity'] for e in self.client.call('map.read',grid=self.fixture['grid'],bounds=[0,0,10,10])['entities']}
        self.client.call('placement',parent=self.fixture['grid'],prototype=prototype,
                         positions=[{'x':x,'y':y} for key,x,y in specs])
        def selected():
            rows=self.client.call('map.read',grid=self.fixture['grid'],bounds=[0,0,10,10])['entities']
            return [e for e in rows if e['entity'] not in before and e.get('prototype')==prototype]
        rows=wait_for(selected,lambda rows:len(rows)==len(specs),'Placement identity/count unknown; never repeat')
        for key,x,y in specs:
            matches=[e for e in rows if abs(e['x']-x)<.05 and abs(e['y']-y)<.05]
            require(len(matches)==1,'Unique newly placed fixture at requested position required')
            net=matches[0]['entity'];uid=self.client.server_uid(net)
            identity=self.fields(uid,'MetaData/NetEntity','MetaData/EntityPrototype/ID','Transform/Anchored')
            require(str(identity['MetaData/NetEntity'])==str(net) and identity['MetaData/EntityPrototype/ID']==prototype,
                    'Fixture identity differs')
            self.own(key,net,uid)
            require(identity['Transform/Anchored'] is anchored,'Fixture anchoring differs')

    def extra(self, proto):
        if proto in self.owned: return
        owned=spawn_batch(self.client,[proto]);uid=owned[proto]
        fields=self.fields(uid,'MetaData/NetEntity','MetaData/EntityPrototype/ID')
        require(fields['MetaData/EntityPrototype/ID']==proto,'Extra fixture identity mismatch')
        self.own(proto,fields['MetaData/NetEntity'],uid)

    def equip(self, proto):
        if self.held():
            self.input('Drop');wait_for(self.held,lambda h:not h,'Drop did not empty active hand')
        self.pickup(proto)

    def setup(self):
        observer=self.client.call('entity')
        require(self.is_ghost(observer) and observer['map']==str(self.fixture['mapId']),'Prepared observer/map required')
        p=self.position(observer);require(abs(p['worldX']-5.5)<.05 and abs(p['worldY']-2.5)<.05,'Observer must start at APC origin')
        super().setup();self.move()
        require(self.fields(self.actor_uid,'GravityAffected/Weightless')['GravityAffected/Weightless'] is False,'Arena gravity required')
        self.place('GeneratorBasic15kW',[('generator',1.5,2.5)])
        self.place('SubstationBasicEmpty',[('substation',2.5,2.5)])
        self.place('CableHV',[('hv0',1.5,2.5),('hv1',2.5,2.5)])
        self.place('CableMV',[('mv0',2.5,2.5),('mv1',3.5,2.5),('mv2',4.5,2.5),('mv3',5.5,2.5)])
        self.place('PoweredSmallLight',[('small',4.5,4.5)])
        self.place('Poweredlight',[('tube',6.5,4.5)])
        self.extra('EngineeringIDCard');self.pickup('EngineeringIDCard')
        for key in ('small','tube'):
            need=self.fields(self.owned[key],'ApcPowerReceiver/NeedsPower','ApcPowerReceiver/PowerDisabled')
            require(need=={'ApcPowerReceiver/NeedsPower':True,'ApcPowerReceiver/PowerDisabled':False},'Consumer has power bypass/disable')
            self.wait_light(key,True,timeout=20)
        self.save('baseline',self.network())

    def client_fields(self, key, *fields):
        entity=self.client.call('entity',entity=self.nets[key]);uid=entity['clientUid']
        paths=[f'/entity/{uid}/{f}' for f in fields]
        result=self.client.call('vv.readMany',side='client',paths=paths)
        return {f:(appearance_state(item['value']) if f=='Appearance/AppearanceData' else native(item['value']))
                for f,item in zip(fields,result['items'])}

    def light(self, key):
        fields=self.fields(self.owned[key],'ApcPowerReceiver/Powered','ApcPowerReceiver/NetworkLoad/ReceivingPower','ApcPowerReceiver/Load',
                           'PoweredLight/On','PointLight/Enabled')
        visual=appearance_state(self.client.call('vv.read',path=f"/entity/{self.owned[key]}/Appearance/AppearanceData"))
        cf=self.client_fields(key,'PointLight/Enabled','Appearance/AppearanceData')
        return {'powered':fields['ApcPowerReceiver/Powered'],'received':fields['ApcPowerReceiver/NetworkLoad/ReceivingPower'],
                'load':fields['ApcPowerReceiver/Load'],'on':fields['PoweredLight/On'],
                'visual':visual,'lit':visual=='On','lightEnabled':fields['PointLight/Enabled'],
                'clientLightEnabled':cf['PointLight/Enabled'],'clientLit':cf['Appearance/AppearanceData']=='On',
                'clientVisual':cf['Appearance/AppearanceData']}

    def wait_light(self, key, lit, timeout=6):
        def matches(s):
            try: validate_light(s,lit);return s['clientLit'] is lit
            except ValueError:return False
        state=wait_for(lambda:self.light(key),matches,'Actual light did not settle: '+key,timeout=timeout)
        return self.save(key+('_lit' if lit else '_dark'),state)

    def both(self, lit):
        return {k:self.wait_light(k,lit) for k in ('small','tube')}

    def network(self):
        return {'generator':self.fields(self.owned['generator'],'PowerSupplier/Enabled','PowerSupplier/CurrentSupply'),
                'substation':self.fields(self.owned['substation'],'PowerNetworkBattery/CurrentReceiving','PowerNetworkBattery/CurrentSupply','PowerNetworkBattery/NetworkBattery/CurrentStorage'),
                'apc':self.read('Apc/MainBreakerEnabled','PowerNetworkBattery/CanDischarge','PowerNetworkBattery/CurrentReceiving',
                                'PowerNetworkBattery/CurrentSupply','PowerNetworkBattery/NetworkBattery/CurrentStorage','Battery/MaxCharge','Battery/ChargeRate')}

    def charge(self):
        charge=self.read('PowerNetworkBattery/NetworkBattery/CurrentStorage')['PowerNetworkBattery/NetworkBattery/CurrentStorage']
        require(isinstance(charge,(float,int)),'Authoritative network storage unavailable')
        return charge

    def supplier(self, enabled):
        self.client.call('vv.write',path=f"/entity/{self.owned['generator']}/PowerSupplier/Enabled",value=str(enabled).lower())
        wait_for(lambda:self.fields(self.owned['generator'],'PowerSupplier/Enabled','PowerSupplier/CurrentSupply'),
                 lambda s:s['PowerSupplier/Enabled'] is enabled and (enabled or s['PowerSupplier/CurrentSupply']==0),
                 'Source state/supply did not settle')

    def set_charge(self, key, percent):
        self.command(f'setbatterypercent {self.nets[key]} {percent}')

    def click(self, *, name=None, text=None, side=None):
        ui=self.client.call('ui')
        controls=[c for c in ui['controls'] if c['type']=='Button' and not c['disabled']
                  and (name is None or c.get('name')==name) and (text is None or c.get('text')==text)]
        if side is not None:
            require(len(controls)==2,'Two port buttons required: '+str(text))
            controls=sorted(controls,key=lambda c:c['x']);controls=[controls[side]]
        require(len(controls)==1,'Unique enabled UI button required: '+str(name or text))
        self.client.call('ui.act',snapshot=ui['snapshot'],id=controls[0]['id'],action='click')

    def close_ui(self, kind):
        self.client.call('input',kind='key',key='Escape')
        wait_for(lambda:self.client.call('ui',filter=kind),lambda u:not any(c['type']==kind for c in u['controls']),'UI did not close: '+kind)

    def breaker(self, enabled):
        self.move();self.equip('EngineeringIDCard')
        self.input('ActivateItemInWorld',self.nets['APCBasic'])
        wait_for(lambda:self.client.call('ui',filter='ApcMenu'),lambda u:any(c['type']=='ApcMenu' for c in u['controls']),'APC menu did not open')
        self.click(name='BreakerButton')
        state=wait_for(lambda:self.read('Apc/MainBreakerEnabled','PowerNetworkBattery/CanDischarge'),
                       lambda s:all(v is enabled for v in s.values()),'Native APC breaker did not change both fields')
        self.save('breaker_'+str(enabled),state);self.close_ui('ApcMenu')

    def register_bulb(self):
        bulbs=self.client.call('entity',entity=self.nets['small'])['containers'].get('light_bulb',[])
        require(len(bulbs)==1,'Original owned bulb required')
        self.own('originalBulb',bulbs[0],self.client.server_uid(str(bulbs[0])))
        return str(bulbs[0])

    def eject(self, net):
        self.move(4.5,3.5)
        if self.held():self.input('Drop');wait_for(self.held,lambda h:not h,'Empty hand required')
        self.input('Use',self.nets['small'])
        wait_for(self.held,lambda h:h==[net],'Native bulb ejection failed',timeout=5)
        require(not self.client.call('entity',entity=self.nets['small'])['containers'].get('light_bulb',[]),'Fixture not empty after ejection')
        self.save('ejected_'+net,{'held':self.held(),'light':self.wait_light('small',False)})

    def insert(self, key):
        self.move(4.5,3.5)
        if self.held()!=[self.nets[key]]:self.equip(key)
        self.input('Use',self.nets['small'])
        wait_for(lambda:self.client.call('entity',entity=self.nets['small'])['containers'].get('light_bulb',[]),
                 lambda h:h==[self.nets[key]],'Native bulb insertion failed')
        wait_for(self.held,lambda h:not h,'Inserted bulb remains in hand')

    def execute(self):
        s=self.scenario
        if s=='apc-breaker':
            self.breaker(False);self.save('breaker_off_lights',self.both(False));self.save('breaker_off_network',self.network())
            self.breaker(True);self.save('breaker_on_lights',self.both(True))
        elif s in ('source-restore','battery-backup'):
            self.supplier(False);self.set_charge('substation',0)
            self.set_charge('APCBasic',1 if s=='battery-backup' else 0)
            if s=='battery-backup':
                self.both(True);before=self.save('backup_charge_before',self.charge());time.sleep(.75)
                after=self.save('backup_charge_after',self.charge());validate_battery_flow(before,after,'discharge')
                self.save('backup_network',self.network())
            self.save('source_off_lights',self.both(False));self.save('source_off_network',self.network())
            low=self.charge();self.supplier(True);self.both(True)
            high=wait_for(self.charge,lambda charge:charge>low+10,'APC did not charge after source restoration',timeout=10)
            validate_battery_flow(low,high,'charge');self.save('recharged',{'before':low,'after':high,'network':self.network()})
        elif s=='cable-repair':
            delete_owned(self.client,{'mv1':self.owned['mv1']});self.owned.pop('mv1');self.nets.pop('mv1')
            self.set_charge('APCBasic',0);self.save('broken_cable_lights',self.both(False));self.save('broken_cable_network',self.network())
            self.place('CableMV',[('mv1',3.5,2.5)]);self.save('repaired_cable_lights',self.both(True));self.save('repaired_network',self.network())
        elif s=='consumer-disable':
            path=f"/entity/{self.owned['small']}/ApcPowerReceiver/PowerDisabled"
            self.client.call('vv.write',path=path,value='true');self.wait_light('small',False);self.wait_light('tube',True)
            self.client.call('vv.write',path=path,value='false');self.both(True)
        elif s in ('bulb-remove','bulb-replace','light-tune'):
            original=self.register_bulb()
            if s=='light-tune':
                self.command(f"setambientlight {self.fixture['mapId']} 0 0 0 255")
                self.client.call('vv.write',path=f"/entity/{self.owned['tube']}/ApcPowerReceiver/PowerDisabled",value='true');self.wait_light('tube',False)
                self.move(4.5,3.5);self.save('render_before',self.client.call('screenshot'))
            if s=='bulb-replace':self.extra('LightBulbBroken')
            self.breaker(False);self.both(False);self.eject(original)
            if s=='bulb-remove':
                self.breaker(True);state=self.wait_light('small',False);control=self.wait_light('tube',True)
                validate_unlit_fixture(state,control,'Empty');self.save('empty_with_live_control',{'fixture':state,'control':control})
                self.insert('originalBulb');self.both(True)
            elif s=='bulb-replace':
                self.insert('LightBulbBroken');self.breaker(True)
                state=self.wait_light('small',False);control=self.wait_light('tube',True)
                validate_unlit_fixture(state,control,'Broken');self.save('broken_with_live_control',{'fixture':state,'control':control})
                bulb=self.save('broken_bulb',self.fields(self.owned['LightBulbBroken'],'LightBulb/State'))
                require(bulb['LightBulb/State']=='Broken','Expected actual broken bulb state')
                self.eject(self.nets['LightBulbBroken']);self.insert('originalBulb');self.both(True)
            else:
                uid=self.owned['originalBulb']
                self.client.call('vv.writeMany',items=[{'path':f'/entity/{uid}/LightBulb/Color','value':'"#4D8DFF"'},
                                  {'path':f'/entity/{uid}/LightBulb/LightRadius','value':'3'}, {'path':f'/entity/{uid}/LightBulb/LightEnergy','value':'1.5'}])
                self.insert('originalBulb');self.breaker(True);self.wait_light('small',True)
                def tuned():
                    return self.client_fields('small','PointLight/Color','PointLight/Radius','PointLight/Energy')
                params=wait_for(tuned,lambda v:str(v['PointLight/Color']).lower().startswith('#4d8dff') and v['PointLight/Radius']==3 and v['PointLight/Energy']==1.5,'Derived client light parameters did not update')
                self.save('tuned_client_light',params);self.save('tuned_bulb',self.fields(uid,'LightBulb/Color','LightBulb/LightRadius','LightBulb/LightEnergy'))
                self.move(4.5,3.5);self.save('render_after',self.client.call('screenshot'))
        elif s=='light-switch':
            if 'switch' not in self.owned:self.place('SignalSwitch',[('switch',5.5,5.5)],anchored=False)
            self.extra('NetworkConfigurator');self.move(5.5,4.5);self.equip('NetworkConfigurator')
            self.input('Use',self.nets['switch']);self.input('Use',self.nets['small'])
            wait_for(lambda:self.client.call('ui',filter='NetworkConfiguratorLinkMenu'),lambda u:any(c['type']=='NetworkConfiguratorLinkMenu' for c in u['controls']),'Link port UI did not open')
            for text in ('Вкл','Выкл'):
                self.click(text=text,side=0);self.click(text=text,side=1)
                # Server acknowledgement rebuilds all port controls. Let the
                # new UI state arrive before obtaining the next fresh handles.
                time.sleep(.3)
            self.click(name='ButtonOk');self.input('Drop');wait_for(self.held,lambda h:not h,'Configurator drop failed')
            for enabled in (True,False,True):
                time.sleep(.55)  # Native SignalSwitch UseDelay; never resend a missed toggle.
                self.input('ActivateItemInWorld',self.nets['switch'])
                wait_for(lambda:self.fields(self.owned['switch'],'SignalSwitch/State'),lambda v:v['SignalSwitch/State'] is enabled,'Switch state did not change')
                self.save('switch_'+str(enabled),{'linked':self.wait_light('small',enabled),'unlinked':self.wait_light('tube',True)})
        return ['native existing-entity operations','real source/cables/APC, NeedsPower=true',
                'actual server and client light observed','scenario-specific effects verified'],'power_'+s.replace('-','_')+'_only'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--process-id',type=int,required=True)
    p.add_argument('--scenario',choices=CASES,action='append');p.add_argument('--fixture',type=Path,default=ROOT/'bin/GmTest/12415/power-fixture.json')
    p.add_argument('--output',type=Path,default=ROOT/'bin/GmKnowledge/power-light-trials.jsonl');args=p.parse_args()
    fixture=json.loads(args.fixture.read_text(encoding='utf-8-sig'))
    with Journal(args.output) as journal:
        c=JournaledClient(args.process_id,journal);status=c.observe_session();require_test_context(status,c.session)
        require(c.session==fixture['session'],'Stale fixture session')
        cases={'power-'+s+':APCBasic':s for s in args.scenario or CASES}
        for case in pending_power_cases(journal.previous,list(cases),c.session):
            c.case=case;journal.write('case_started',case=case,id='APCBasic',scenario='power-'+cases[case],session=c.session)
            trial=PowerTrial(c,cases[case],fixture)
            try:
                trial.setup();checks,scope=trial.execute();trial.cleanup()
                journal.write('result',case=case,id='APCBasic',scenario=trial.family,status='passed',verification='in_game',
                              checks=checks,gameplayMechanics=scope,evidence=trial.evidence,session=c.session,cleanupVerified=True)
                print(json.dumps({'case':case,'status':'passed'}),flush=True)
            except Exception as exc:
                journal.write('stopped',case=case,id='APCBasic',scenario=trial.family,status='unknown',error=str(exc),owned=trial.owned,
                              netEntities=trial.nets,originalActor=trial.original_actor,evidence=trial.evidence,cleanupVerified=False)
                print(json.dumps({'case':case,'status':'unknown','error':str(exc)}),file=sys.stderr);return 2
    return 0


if __name__=='__main__':sys.exit(main())
