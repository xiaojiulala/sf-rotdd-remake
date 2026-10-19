"""Controlled ordinary movement setup; no assumptions about actual scene reachability."""
import itertools,struct
try:
 from .catalog_map_attributes import bg0_value
except ImportError:
 from catalog_map_attributes import bg0_value
ACTORS=[0x2200000+i*0x400 for i in range(4)]
CONTEXT=0x2300000
ATTRS=0x2400000
GRID=0x2500000
WORLD=0x2210000
RETURNS=(0x647E,0x64C6,0x650A,0x657C,0x65BC,0x65F8,0x6668,0x66AA,0x6718,0x6754)
NEIGHBOR_RETURNS=(0x6556,0x6642,0x66F6,0x679E)
GROUPS={0:(0,1,2),4:(3,4,5),2:(6,7),6:(8,9)}

def trunc8(v):return v//8 if v>=0 else -((-v)//8)

def coordinates(x,y):return [(x,y-8),(x+8,y-8),(x+16,y-8),(x,y+16),(x+8,y+16),(x+16,y+16),(x+24,y),(x+24,y+8),(x-8,y),(x-8,y+8)]

def blocked(value,selector):return value==1 or value>=9 or (value==0 if selector==0x9A else value==6)

def spec(family,selector=0,**kwargs):return dict(family=family,selector=selector,direction=0,attribute=2 if selector==0x9A else 0,field0=0,occupant=-1,collision_check=1,speed=0,x=48,y=64,dynamic=0,point_override=None)|kwargs

def specs():
 rows=[]
 for sel,d,value,kind,hit,check in itertools.product((0,0x9A),(0,2,4,6),range(16),(0,2),(-1,3),(0,1)):rows.append(spec('uniform',sel,direction=d,attribute=value,field0=kind,occupant=hit,collision_check=check))
 for sel,point,value,d in itertools.product((0,0x9A),range(10),range(16),(0,2,4,6)):
  if value!=(2 if sel==0x9A else 0):rows.append(spec('single_point',sel,direction=d,point_override=[point,value]))
 for sel,d,x,y in itertools.product((0,0x9A),(0,2,4,6),(-1,0,7,8,24,48,168,169),(0,15,16,24,64,144,145)):rows.append(spec('boundary',sel,direction=d,x=x,y=y))
 for sel,d,dynamic,check in itertools.product((0,0x9A),(0,2,4,6),(0,1,254,255),(0,1)):rows.append(spec('dynamic',sel,direction=d,dynamic=dynamic,collision_check=check))
 for sel,d,speed,kind in itertools.product((0,0x9A),(0,2,4,6,1,3,5,7,8,9,0xFFFFFFFF),(0,1,2,3,4,0xFFFFFFFF),(0,1,2,3,4)):rows.append(spec('controls',sel,direction=d,speed=speed,field0=kind))
 return rows

def inputs(s):
 state=bytearray(512)
 for off,v in ((0,s['field0']),(0x14,s['x']),(0x18,s['y']),(0x1C,99),(0x30,99),(0x34,99),(0x38,100),(0x3C,101),(0x40,102),(0x44,103),(0x48,trunc8(s['x'])),(0x4C,trunc8(s['y'])),(0x54,104),(0x58,105),(0x64,0),(0x8C,s['selector'])):struct.pack_into('<I',state,off,v&0xFFFFFFFF)
 other=bytearray(512);struct.pack_into('<I',other,0x48,trunc8(s['x'])&0xFFFFFFFF);struct.pack_into('<I',other,0x4C,trunc8(s['y'])&0xFFFFFFFF);struct.pack_into('<I',other,0x88,int(s['occupant']==3));actors=[bytes(state),bytes(512),bytes(512),bytes(other)];raw=bytearray([s['attribute']*17])*240
 if s['point_override'] is not None:
  point,value=s['point_override'];x,y=coordinates(s['x'],s['y'])[point];i=(y//8)*24+x//8
  if i&1:raw[i//2]=(raw[i//2]&0xF0)|value
  else:raw[i//2]=(raw[i//2]&15)|(value<<4)
 return actors,bytes(raw)

def model(s):
 actors,raw=inputs(s);before=b''.join(actors);after=bytearray(before);queries=[];requests=[];writes=[]
 def write(off,value,pc):
  value&=0xFFFFFFFF;struct.pack_into('<I',after,off,value);writes.append([0,off,4,value,0x8000000+pc])
 x,y=s['x'],s['y'];d=s['direction'];write(0x30,0,0x645E);write(0x38,x,0x6462);write(0x3C,y,0x6468)
 for (qx,qy),pc in zip(coordinates(x,y),RETURNS):queries.append([qx,qy,1,0x8000000+pc,bg0_value(raw,24,20,qx,qy,1,s['dynamic'])])
 if s['field0'] not in (2,3):
  tx,ty=trunc8(x),trunc8(y)
  for (qx,qy),pc in zip(((tx,ty-1),(tx,ty+1),(tx+1,ty),(tx-1,ty)),NEIGHBOR_RETURNS):requests.append([WORLD,0,qx,qy,d,0x8000000+pc,s['occupant']])
 if s['speed'] in (0,1,2,3):write(0x34,(2,4,16,32)[s['speed']],0x67E6)
 stopped=s['collision_check'] and (any(blocked(queries[i][4],s['selector']) for i in GROUPS.get(d,())) or (s['field0'] not in (2,3) and s['occupant']>=0))
 accepted=d in GROUPS and not stopped
 if accepted:
  if d==0:changes=((0x40,x,0x72EE),(0x44,y-8,0x7306),(0x54,0,0x730A),(0x1C,0,0x55DC),(8,2,0x7316),(0x4C,trunc8(y)-1,0x7324))
  elif d==4:changes=((0x40,x,0x7332),(0x44,y+8,0x734A),(0x54,4,0x734E),(0x1C,4,0x55DC),(8,2,0x735A),(0x4C,trunc8(y)+1,0x7368))
  elif d==2:changes=((0x40,x+8,0x738E),(0x44,y,0x7390),(0x58,2,0x7394),(0x1C,2,0x55DC),(8,2,0x739E),(0x48,trunc8(x)+1,0x73AC))
  else:changes=((0x40,x-8,0x73D2),(0x44,y,0x73D4),(0x58,6,0x73D8),(0x1C,6,0x55DC),(8,2,0x73E4),(0x48,trunc8(x)-1,0x73F2))
  for off,value,pc in changes:write(off,value,pc)
 return before,bytes(after),dict(queries=queries,requests=requests,writes=writes,return_value=0 if accepted else -1)
