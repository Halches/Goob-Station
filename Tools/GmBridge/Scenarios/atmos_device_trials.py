"""Native atmospheric device checks through MCP; explicit owned local fixture only."""
import json
import math
import time
from repair_room import native, tile_path
from item_behavior_trials import wait_for, require


def validate_transfer(source_before, source_after, dest_before, dest_after, tolerance=.003):
    if not all(len(x)==len(source_before) for x in (source_after,dest_before,dest_after)):
        raise ValueError('Different gas vectors')
    loss=[a-b for a,b in zip(source_before,source_after)]
    gain=[b-a for a,b in zip(dest_before,dest_after)]
    if not all(math.isfinite(v) for v in loss+gain) or sum(loss)<=tolerance:
        raise ValueError('No positive finite gas transfer')
    if any(abs(a-b)>tolerance for a,b in zip(loss,gain)):
        raise ValueError('Gas is not conserved for every species')


def validate_stopped(before, after, *, reserve, tolerance=.003):
    if not math.isfinite(reserve) or reserve<=tolerance or len(before)!=len(after) or any(
            not math.isfinite(a) or not math.isfinite(b) or abs(a-b)>tolerance for a,b in zip(before,after)):
        raise ValueError('Stopped flow must remain stable with a nonzero reserve/gradient')


class AtmosFixture:
    def __init__(self,client,state):
        self.c,self.s=client,state
        require(client.session==state['session'],'Fixture session changed')

    def path(self,key,field):return f"/entity/{self.s['owned'][key]['uid']}/{field}"
    def read(self,key,*fields):
        paths=[self.path(key,f) for f in fields]
        values=self.c.read_many(paths)
        return {f:values[p] for f,p in zip(fields,paths)}
    def write(self,key,**fields):
        self.c.call('vv.writeMany',items=[{'path':self.path(key,k),'value':json.dumps(v) if not isinstance(v,str) else v} for k,v in fields.items()])
    def node(self,key,node='pipe'):return self.path(key,f'NodeContainer/Nodes[{node}]/Air')
    def gas(self,base):
        fields=['Moles','Volume','Pressure','Temperature']
        values=self.c.read_many([base+'/'+f for f in fields])
        return {f:values[base+'/'+f] for f in fields}
    def setgas(self,base,moles,temperature=293.15):
        self.c.call('vv.writeMany',items=[{'path':base+'/Moles','value':json.dumps(moles+[0]*(16-len(moles)))},
                                       {'path':base+'/Temperature','value':str(temperature)}])
    def room_paths(self):
        return [tile_path(self.s['gridUid'],(x,y))+'/Air' for y in range(1,4) for x in range(1,4)]
    def room(self):
        values=self.c.read_many([p+'/Moles' for p in self.room_paths()])
        require(all(isinstance(v,list) for v in values.values()),'All nine gas tiles are required')
        return [sum(v[i] for v in values.values()) for i in range(16)]
    def setroom(self,pressure=90,co2=0):
        moles=pressure*2500/(8.3144626*293.15)
        mixture=[moles*.21,moles*(.79-co2),moles*co2]+[0]*13
        self.c.call('vv.writeMany',items=[{'path':p+'/'+field,'value':json.dumps(value)}
            for p in self.room_paths() for field,value in [('Moles',mixture),('Temperature',293.15)]])
        time.sleep(.5)
    def place(self,key,proto,x,y,direction='South'):
        require(key not in self.s['owned'],'Fixture key already exists')
        before={e['entity'] for e in self.c.call('map.read',grid=self.s['grid'],bounds=[0,0,10,10])['entities']}
        self.c.call('placement',parent=self.s['grid'],prototype=proto,direction=direction,positions=[{'x':x,'y':y}])
        def added():return [e for e in self.c.call('map.read',grid=self.s['grid'],bounds=[0,0,10,10])['entities'] if e['entity'] not in before and e['prototype']==proto and abs(e['x']-x)<.03 and abs(e['y']-y)<.03]
        rows=wait_for(added,lambda a:len(a)==1,'New fixture not identified; do not repeat',timeout=10)
        self.s['owned'][key]={'net':rows[0]['entity'],'uid':self.c.server_uid(rows[0]['entity']),'proto':proto,'x':x,'y':y}
    def input(self,function,key):
        self.c.call('input',kind='function',function=function,action='tap',entity=self.s['owned'][key]['net'])
    def click(self,name=None,text=None):
        ui=self.c.call('ui');items=[x for x in ui['controls'] if x['type'] in ('Button','CheckBox') and not x['disabled'] and (name is None or x.get('name')==name) and (text is None or x.get('text')==text)]
        require(len(items)==1,'Unique UI control required: '+str(name or text))
        self.c.call('ui.act',snapshot=ui['snapshot'],id=items[0]['id'],action='click')
