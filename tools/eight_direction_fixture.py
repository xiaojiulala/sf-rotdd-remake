"""Bounded model of 6868; return values remain raw observations, not movement success flags."""
import struct,itertools
try:
 from .normal_movement_fixture import ACTORS,WORLD,inputs as ordinary_inputs,coordinates as ordinary_coordinates,trunc8,blocked
 from .catalog_map_attributes import bg0_value
except ImportError:
 from normal_movement_fixture import ACTORS,WORLD,inputs as ordinary_inputs,coordinates as ordinary_coordinates,trunc8,blocked
 from catalog_map_attributes import bg0_value
Q14=(0x6A34,0x6A7A,0x6ABE,0x6B38,0x6B7A,0x6BB6,0x6C2E,0x6C70,0x6CE2,0x6D24,0x6D92,0x6E04,0x6E76,0x6EE8)
Q4={False:(0x69C4,0x69E2,0x69FC,0x6A16),True:(0x68C6,0x6908,0x694A,0x6988)}
R8=(0x6B0E,0x6C04,0x6CC0,0x6D72,0x6DE6,0x6E58,0x6ECA,0x6F3C)
OFFSETS=((0,-1),(0,1),(1,0),(-1,0),(1,-1),(-1,-1),(1,1),(-1,1))
FUNCTIONS={0:0x80072E8,4:0x800732C,2:0x8007370,6:0x80073B4,1:0x80073FC,7:0x8007448,3:0x8007494,5:0x80074E0}

def coordinates(s):
 x,y=s['x'],s['y']
 return [(x,y-16),(x,y+16),(x+24,y),(x-24,y)] if s['step_mode'] else ordinary_coordinates(x,y)+[(x+24,y-8),(x-8,y-8),(x+24,y+16),(x-8,y+16)]

def inputs(s):
 base=dict(s,point_override=None);actors,raw=ordinary_inputs(base);actors=[bytearray(a) for a in actors];struct.pack_into('<I',actors[0],0x1C,s['facing']);struct.pack_into('<I',actors[0],0xAC,s['field_ac']);raw=bytearray(raw)
 ox,oy=s.get('obstacle_offset',[0,0]);struct.pack_into('<I',actors[3],0x48,(trunc8(s['x'])+ox)&0xFFFFFFFF);struct.pack_into('<I',actors[3],0x4C,(trunc8(s['y'])+oy)&0xFFFFFFFF)
 overrides=([s['point_override']] if s['point_override'] is not None else [])+s.get('point_overrides',[])
 for point,value in overrides:
  x,y=coordinates(s)[point];i=(y//8)*24+x//8
  if i&1:raw[i//2]=(raw[i//2]&0xF0)|value
  else:raw[i//2]=(raw[i//2]&15)|(value<<4)
 return [bytes(a) for a in actors],bytes(raw)

def model(s):
 actors,raw=inputs(s);before=b''.join(actors);after=bytearray(before);queries=[];requests=[];writes=[];helpers=[];x,y=s['x'],s['y'];d=s['direction'];f=s['facing'];mode=s['step_mode']
 def write(off,value,pc):
  value&=0xFFFFFFFF;struct.pack_into('<I',after,off,value);writes.append([0,off,4,value,0x8000000+pc])
 def face(v):write(0x1C,v,0x55DC)
 def helper(direction,arg=0):
  helpers.append(dict(function=FUNCTIONS[direction],args=[ACTORS[0],x&0xFFFFFFFF,y&0xFFFFFFFF,arg&0xFFFFFFFF]));duration=struct.unpack_from('<I',after,0x34)[0]
  if direction==0:
   write(0x40,x,0x72EE);write(0x44,y-(16 if arg else 8),0x72F8 if arg else 0x7306)
   if arg:write(0x34,duration*2,0x72FE)
   write(0x54,0,0x730A);face(0);write(8,2,0x7316);write(0x4C,trunc8(y)-1,0x7324)
  elif direction==4:
   write(0x40,x,0x7332);write(0x44,y+(16 if arg else 8),0x733C if arg else 0x734A)
   if arg:write(0x34,duration*2,0x7342)
   write(0x54,4,0x734E);face(4);write(8,2,0x735A);write(0x4C,trunc8(y)+1,0x7368)
  elif direction==2:
   write(0x40,x+(24 if arg else 8),0x737E if arg else 0x738E)
   if arg:write(0x34,duration*3,0x7386)
   write(0x44,y,0x7390);write(0x58,2,0x7394);face(2);write(8,2,0x739E);write(0x48,trunc8(x)+1,0x73AC)
  elif direction==6:
   write(0x40,x-(24 if arg else 8),0x73C2 if arg else 0x73D2)
   if arg:write(0x34,duration*3,0x73CA)
   write(0x44,y,0x73D4);write(0x58,6,0x73D8);face(6);write(8,2,0x73E4);write(0x48,trunc8(x)-1,0x73F2)
  elif direction==1:
   write(0x40,x+8,0x7408);write(0x44,y-8,0x740E)
   if arg not in (0,2):face(2)
   write(8,2,0x7422);write(0x48,trunc8(x)+1,0x7430);write(0x4C,trunc8(y)-1,0x743E)
  elif direction==7:
   write(0x44,y-8,0x7454);write(0x40,x-8,0x745A)
   if arg not in (0,6):face(6)
   write(8,2,0x746E);write(0x48,trunc8(x)-1,0x747C);write(0x4C,trunc8(y)-1,0x748A)
  elif direction==3:
   write(0x44,y+8,0x74A0);write(0x40,x+8,0x74A6)
   if arg not in (2,4):face(2)
   write(8,2,0x74BA);write(0x48,trunc8(x)+1,0x74C8);write(0x4C,trunc8(y)+1,0x74D6)
  else:
   write(0x44,y+8,0x74EC);write(0x40,x-8,0x74F2)
   if arg not in (4,6):face(6)
   write(8,2,0x7506);write(0x48,trunc8(x)-1,0x7514);write(0x4C,trunc8(y)+1,0x7522)
 write(0x30,0,0x6882);write(0x38,x,0x6886);write(0x3C,y,0x688C)
 pcs=Q4[bool(s['field_ac'])] if mode else Q14
 for (qx,qy),pc in zip(coordinates(s),pcs):queries.append([qx,qy,1,0x8000000+pc,bg0_value(raw,24,20,qx,qy,1,s['dynamic'])])
 if mode:
  b=[int(blocked(q[4],s['selector']) if s['field_ac'] else q[4]==255) for q in queries];n,south,e,w=b;ne=nw=se=sw=0
 else:
  b=[int(blocked(q[4],s['selector'])) for q in queries];n=b[0]+b[1]*2+b[2]*4;south=b[3]+b[4]*2+b[5]*4;e=b[6]+b[7]*2;w=b[8]+b[9]*2;ne,nw,se,sw=b[10:14];scores=[n,south,e,w,ne,nw,se,sw]
  if s['field0'] not in (2,3):
   tx,ty=trunc8(x),trunc8(y);ox,oy=s.get('obstacle_offset',[0,0])
   for i,((dx,dy),pc) in enumerate(zip(OFFSETS,R8)):
    hit=s['occupant']==3 and abs(dx-ox)<=2 and abs(dy-oy)<=1;requests.append([WORLD,0,tx+dx,ty+dy,d,0x8000000+pc,3 if hit else -1]);scores[i]+=100 if hit else 0
  n,south,e,w,ne,nw,se,sw=scores
 if s['speed'] in (0,1,2):write(0x34,(2,4,16)[s['speed']],0x6F6E)
 ret=1
 if mode:
  score={0:n,4:south,2:e,6:w}.get(d)
  if score is not None:
   if not score:helper(d,mode)
   else:face(d)
 elif d in (0,2,4,6):
  score={0:n,4:south,2:e,6:w}[d]
  if score==0:helper(d)
  elif score>99:face(d);ret=0
  else:
   alternate=None
   if d==0:
    if score==1 and e==0 and ne==0:alternate=2
    elif score==4 and w==0 and nw==0:alternate=6
   elif d==4:
    if score==1 and e==0 and se==0:alternate=2
    elif score==4 and w==0 and sw==0:alternate=6
   elif d==2:
    if score==1 and south==0 and se==0:alternate=4
    elif score==2 and n==0 and ne==0:alternate=0
   else:
    if score==1 and south==0 and sw==0:alternate=4
    elif score==2 and n==0 and nw==0:alternate=0
   if alternate is not None:helper(alternate)
   else:ret=0
   face(d)
 elif d in (1,7,3,5):
  vert,horiz,corner=({1:(0,2,ne),7:(0,6,nw),3:(4,2,se),5:(4,6,sw)})[d];vs={0:n,4:south}[vert];hs={2:e,6:w}[horiz]
  if vs==hs==corner==0:helper(d,f)
  elif f==vert and hs==0:helper(horiz)
  elif f==horiz and vs==0:helper(vert)
  elif hs==0:helper(horiz)
  elif vs==0:helper(vert)
 return before,bytes(after),dict(queries=queries,requests=requests,helpers=helpers,writes=writes,native_scores=[n,south,e,w,ne,nw,se,sw],native_return=ret)


def spec(family,selector=0,**kw):return dict(family=family,selector=selector,direction=0,attribute=2 if selector==0x9A else 0,field0=0,occupant=-1,speed=0,x=48,y=64,dynamic=0,point_override=None,point_overrides=[],step_mode=0,field_ac=0,facing=0,obstacle_offset=[0,0])|kw

def specs():
 rows=[]
 for sel,d,value,mode,ac in itertools.product((0,0x9A),range(8),range(16),(0,1),(0,1)):rows.append(spec('uniform',sel,direction=d,attribute=value,step_mode=mode,field_ac=ac))
 for sel,point,d,f in itertools.product((0,0x9A),range(14),range(8),(0,2,4,6)):rows.append(spec('single_point',sel,direction=d,facing=f,point_override=[point,1]))
 for sel,point,d,value in itertools.product((0,0x9A),range(14),range(8),(0,6)):
  if value!=(2 if sel==0x9A else 0):rows.append(spec('attribute_roles',sel,direction=d,facing=99,point_override=[point,value]))
 masks=[]
 for group in ((0,1,2),(3,4,5),(6,7),(8,9)):
  for bits in range(1,1<<len(group)):
   if bits.bit_count()>1:masks.append([[group[i],1] for i in range(len(group)) if bits>>i&1])
 for sel,mask,d,f in itertools.product((0,0x9A),masks,range(8),(0,2,4,6)):rows.append(spec('point_masks',sel,direction=d,facing=f,point_overrides=mask))
 offsets=([0,0],[0,-2],[0,2],[3,0],[-3,0],[3,-2],[-3,-2],[3,2],[-3,2],[6,6])
 for sel,d,f,offset,field in itertools.product((0,0x9A),range(8),(0,2,4,6),offsets,(0,2)):rows.append(spec('occupancy',sel,direction=d,facing=f,obstacle_offset=offset,occupant=3,field0=field))
 positions=((-1,64),(0,64),(7,64),(8,64),(24,64),(48,64),(168,64),(169,64),(48,0),(48,15),(48,16),(48,24),(48,144),(48,145))
 for sel,mode,ac,d,(x,y) in itertools.product((0,0x9A),(0,1),(0,1),(*range(8),8,0xFFFFFFFF),positions):rows.append(spec('boundary',sel,direction=d,step_mode=mode,field_ac=ac,x=x,y=y))
 for sel,mode,ac,d,dynamic in itertools.product((0,0x9A),(0,1),(0,1),range(8),(0,1,254,255)):rows.append(spec('dynamic',sel,direction=d,step_mode=mode,field_ac=ac,dynamic=dynamic))
 for sel,mode,ac,d,speed,field in itertools.product((0,0x9A),(0,1),(0,1),(*range(8),8,0xFFFFFFFF),(0,1,2,3,0xFFFFFFFF),(0,2)):rows.append(spec('controls',sel,direction=d,step_mode=mode,field_ac=ac,speed=speed,field0=field,facing=99))
 for sel,d,field in itertools.product((0,0x9A),range(8),(1,3,4)):rows.append(spec('other_field0',sel,direction=d,field0=field,facing=99))
 return rows
