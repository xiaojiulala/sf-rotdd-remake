#!/usr/bin/env python3
"""Trace native map queries, connected object searches and action-field writes."""
import argparse
from collections import Counter
import itertools,json,struct
from pathlib import Path
try:
    from .catalog_people_ui import read,digest
    from .catalog_map_attributes import CONTEXT,bg0_value,sha
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_map_attributes import CONTEXT,bg0_value,sha
    from investigate_original_gaps import LoaderProbe

ACTORS=[0x2200000+i*0x400 for i in range(8)]
WORLD=0x2210000
ATTRS=0x2400000
GRID=0x2500000
DEPENDENCIES=('map-attributes.json','object-queries.json')
RETURNS={0:[0x5948,0x5964,0x597E,0x5998,0x59AE,0x59C4],4:[0x59EC,0x5A06,0x5A22,0x5A3C,0x5A52,0x5A68],2:[0x5AA4,0x5ABE,0x5ADA,0x5AF2,0x5B06,0x5B1A],6:[0x5B42,0x5B5E,0x5B76,0x5B8E,0x5BA2,0x5BB6]}
NEIGHBOR_RETURNS={0:0x8790,4:0x87C0,2:0x87EE,6:0x8818}


def coordinates(direction,x,y):
    if direction==0:return [(x+i,y+j) for j in (-16,-8) for i in (0,8,16)]
    if direction==4:return [(x+i,y+j) for j in (16,24) for i in (0,8,16)]
    if direction==2:return [(x+i,y+j) for j in (0,8) for i in (24,32,40)]
    if direction==6:return [(x+i,y+j) for j in (0,8) for i in (-8,-16,-24)]
    return []


def guard_specs():
    def make(direction,**kwargs):return dict(direction=direction,packed_hex=bytes(60).hex(),occupant=-1,dynamic=0,x=24,y=40,skip=0)|kwargs
    result=[]
    for d in (0,2,4,6):
        result.append(make(d))
        for x,y in coordinates(d,24,40):
            for value in range(1,16):
                raw=bytearray(60);i=(y//8)*12+x//8;raw[i//2]=value if i&1 else value<<4;result.append(make(d,packed_hex=raw.hex()))
        result.extend(make(d,occupant=v) for v in (0,5,0x9A));result.extend(make(d,dynamic=v) for v in (1,254,255));result.extend(make(d,skip=v) for v in (1,2,0xffffffff))
    result.extend(make(d) for d in (1,3,5,7,8,0xffffffff))
    result.extend(make(d,x=x,y=y) for d,x,y in itertools.product((0,2,4,6),(0,8,24,72,80),(0,16,24,40,64,72)))
    return result


def neighbor_specs():return [dict(direction=d,uniform_attribute=v) for d,v in itertools.product((0,2,4,6,1,3,5,7,8),range(16))]
def connected_specs():return [dict(direction=d,selector=s,enabled=e,inside=i) for d,s,e,i in itertools.product((0,2,4,6),(0,0x9A,0x91,0x94,0x95),(0,1),(False,True))]
def motion_specs():return [dict(selector=s,enabled=e,extra94=f,field_b4=b,inside=i,argument=a) for s,e,f,b,i,a in itertools.product((0,0x9A,0x91,0x95),(0,1),(0,1),(0,1),(False,True),list(range(10))+[0xffffffff])]
def all_specs():return [(k,i,s) for k,rows in [('guard',guard_specs()),('neighbor',neighbor_specs()),('connected',connected_specs()),('motion',motion_specs())] for i,s in enumerate(rows)]


def make_actor(fields):
    raw=bytearray(512)
    for offset,value in fields:struct.pack_into('<I',raw,offset,value&0xffffffff)
    return bytes(raw)


def inputs(kind,s):
    if kind=='motion':
        raw=make_actor([(0x14,48),(0x18,64),(0x1C,3),(0x48,6),(0x4C,8),(0x88,s['enabled']),(0x8C,s['selector']),(0x94,s['extra94']),(0xB4,s['field_b4']),(0x30,99),(0x38,100),(0x3C,101),(0x40,102),(0x44,103)])
        return [raw],12,10,bytes(60),0
    if kind=='neighbor':return [make_actor([(0x14,48),(0x18,64)])],24,20,bytes([s['uniform_attribute']*17])*240,0
    if kind=='guard':return [make_actor([(0x14,s['x']),(0x18,s['y']),(0x64,7),(0x8C,0x9A)])],12,10,bytes.fromhex(s['packed_hex']),s['dynamic']
    d=s['direction'];target={0:[3,4],2:[4,5],4:[3,6],6:[2,5]}[d];center=target if s['inside'] else (50,50)
    return [make_actor([(0x14,24),(0x18,40),(0x64,i),(0x8C,0x9A if i==7 else s['selector'] if i==0 else 0),(0x88,s['enabled'] if i==0 else 0),(0x48,center[0]),(0x4C,center[1])]) for i in range(8)],12,10,bytes(60),0


def model(kind,s):
    actors,w,h,raw,dynamic=inputs(kind,s);before=b''.join(actors);after=bytearray(before);e=dict(queries=[],world_requests=[],entity_requests=[],service_requests=[],writes=[],decisions=[])
    def write(index,offset,value,pc):
        struct.pack_into('<I',after,index*512+offset,value);e['writes'].append(dict(actor_index=index,offset=offset,size=4,value=value,pc=pc))
    def query(x,y,flag,ret):
        value=bg0_value(raw,w,h,x,y,flag,dynamic);e['queries'].append(dict(x=x,y=y,dynamic_flag=flag,return_pc=0x8000000+ret,native_value=value));return value
    if kind=='motion':
        active=s['enabled'] and s['inside'];effect=active and s['selector']==0x91;motion=active and s['selector'] not in (0x91,0x95) and s['extra94'] and s['argument'] in (0,1,2,6,7);hit=active and s['selector'] not in (0x91,0x95) and not s['extra94']
        if effect:e['service_requests'].append([0x3000408,0x4C,0]);write(0,0x88,0,0x80055EE)
        if motion:
            for offset,value,pc in [(0,1,0x800640C),(4,6,0x8006404),(0x70,6,0x80076F8),(0x78,7,0x80076FE),(0xC,1,0x8007700)]:write(0,offset,value,pc)
            if not s['field_b4']:
                for offset,value,pc in [(0x38,48,0x8007718),(0x3C,64,0x800771C),(0x40,48,0x8007722),(0x44,56,0x8007728),(0x30,0,0x800772C),(8,1,0x8007730)]:write(0,offset,value,pc)
            write(0,0x90,3,0x80055E2)
        e['native_return']=0 if hit else 0xffffffff
        return before,bytes(after),e
    d=s['direction'];valid=d in RETURNS
    if kind=='neighbor':
        e['world_requests'].append([WORLD,1,d])
        if not valid:e['native_return']=0xffffffff;return before,bytes(after),e
        qxy={0:(56,56),2:(72,64),4:(56,80),6:(40,64)}[d];value=query(*qxy,0,NEIGHBOR_RETURNS[d]);distance=5 if value==10 else 1;target={0:[6,8-distance],2:[6+distance,8],4:[6,8+distance],6:[6-distance,8]}[d]
        e['entity_requests'].append(dict(world=WORLD,self_index=1,tile_xy=target,argument5=0xffffffff));e['native_return']=42;return before,bytes(after),e
    x,y=(s['x'],s['y']) if kind=='guard' else (24,40)
    if kind=='guard' and s['skip']:return before,bytes(after),e
    passed=valid
    if valid:
        for (qx,qy),ret in zip(coordinates(d,x,y),RETURNS[d]):
            if query(qx,qy,1,ret)!=0:passed=False;break
    if passed:
        e['world_requests'].append([WORLD,7,d])
        if kind=='guard':passed=s['occupant']==-1
        else:
            qxy={0:(32,32),2:(48,40),4:(32,56),6:(16,40)}[d];query(*qxy,0,NEIGHBOR_RETURNS[d]);target={0:[3,4],2:[4,5],4:[3,6],6:[2,5]}[d];e['entity_requests'].append(dict(world=WORLD,self_index=7,tile_xy=target,argument5=0xffffffff))
            hit=s['inside'] and s['enabled'] and s['selector'] in (0,0x9A);effect=s['inside'] and s['enabled'] and s['selector'] in (0x91,0x94)
            if effect:e['service_requests'].append([0x3000408,0x4C,0]);write(0,0x88,0,0x80055EE)
            passed=not hit
    final_xy={0:[x,y-16],2:[x+24,y],4:[x,y+16],6:[x-24,y]}.get(d,[x,y]) if passed else [x,y]
    e['decisions'].append(dict(flag=int(passed),xy=final_xy));return before,bytes(after),e


class Probe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        from unicorn.arm_const import UC_ARM_REG_R5,UC_ARM_REG_R6
        self.p=p=LoaderProbe(rom);self.kind=None;self.e=None;self.count=0;self.spec=None
        def signed(v):return v if v<0x80000000 else v-0x100000000
        def hook(cpu,address,size,unused):
            if address in (0x801C874,0x80080EC,0x8020F98):
                cpu.reg_write(p.regs[0],{0x801C874:0x3000400,0x80080EC:0x3000404,0x8020F98:0x3000408}[address]);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
            elif address==0x8021230:
                self.e['service_requests'].append([cpu.reg_read(p.regs[i]) for i in range(3)]);cpu.reg_write(p.regs[0],0);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
            elif address==0x8008738:
                self.e['world_requests'].append([cpu.reg_read(p.regs[i]) for i in range(3)])
                if self.kind=='guard':cpu.reg_write(p.regs[0],self.spec['occupant']&0xffffffff);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
            elif address==0x80086EC:
                self.e['entity_requests'].append(dict(world=cpu.reg_read(p.regs[0]),self_index=cpu.reg_read(p.regs[1]),tile_xy=[cpu.reg_read(p.regs[2]),cpu.reg_read(p.regs[3])],argument5=int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp),4),'little')))
                if self.kind=='neighbor':cpu.reg_write(p.regs[0],42);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
            elif address==0x801F5E4:self.e['queries'].append(dict(x=signed(cpu.reg_read(p.regs[1])),y=signed(cpu.reg_read(p.regs[2])),dynamic_flag=cpu.reg_read(p.regs[3]),return_pc=cpu.reg_read(p.lr)&~1))
            elif address==0x8005BD8:
                self.e['decisions'].append(dict(flag=int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp),4),'little'),xy=[signed(cpu.reg_read(UC_ARM_REG_R5)),signed(cpu.reg_read(UC_ARM_REG_R6))]));cpu.reg_write(p.pc,0x8005CD9)
            else:
                if not self.e['queries'] or self.e['queries'][-1]['return_pc']!=address:raise ValueError('unexpected query return boundary')
                self.e['queries'][-1]['native_value']=cpu.reg_read(p.regs[0])
        def store(cpu,access,address,size,value,unused):
            for i,start in enumerate(ACTORS[:self.count]):
                if start<=address<start+512:self.e['writes'].append(dict(actor_index=i,offset=address-start,size=size,value=value,pc=cpu.reg_read(p.pc)));break
        addresses=[0x801C874,0x80080EC,0x8020F98,0x8021230,0x8008738,0x80086EC,0x801F5E4,0x8005BD8]+[0x8000000+r for group in list(RETURNS.values())+[list(NEIGHBOR_RETURNS.values())] for r in group]
        for address in addresses:p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)

    def run(self,kind,s):
        p=self.p;self.kind=kind;self.spec=s;actors,w,h,raw,dynamic=inputs(kind,s);self.count=len(actors)
        p.cpu.mem_write(CONTEXT,bytes(0x2000));p.cpu.mem_write(CONTEXT+0xC3C,struct.pack('<II',w*8,h*8));p.cpu.mem_write(CONTEXT+0xC5C,struct.pack('<I',ATTRS));p.cpu.mem_write(CONTEXT+0xE10,struct.pack('<I',GRID));p.cpu.mem_write(ATTRS,raw);p.cpu.mem_write(GRID,bytes([dynamic])*64);p.cpu.mem_write(0x3000400,struct.pack('<II',CONTEXT,WORLD))
        for address,blob in zip(ACTORS,actors):p.cpu.mem_write(address,blob)
        world_actors=ACTORS if kind=='connected' else [ACTORS[0]]*(3 if kind=='neighbor' else 8);p.cpu.mem_write(WORLD,struct.pack('<'+'I'*(1+len(world_actors)),len(world_actors),*world_actors))
        self.e=dict(queries=[],world_requests=[],entity_requests=[],service_requests=[],writes=[],decisions=[])
        if kind=='motion':p.call(0x80077A8,[ACTORS[0],6 if s['inside'] else 9,8 if s['inside'] else 10,s['argument']])
        elif kind=='neighbor':p.call(0x8008738,[WORLD,1,s['direction']])
        else:p.call(0x80058F0,[ACTORS[7] if kind=='connected' else ACTORS[0],s['skip'] if kind=='guard' else 0,s['direction'],0])
        if kind in ('motion','neighbor'):self.e['native_return']=p.cpu.reg_read(p.regs[0])
        after=b''.join(bytes(p.cpu.mem_read(a,512)) for a in ACTORS[:self.count]);before,wanted,evidence=model(kind,s)
        if after!=wanted or self.e!=evidence:raise ValueError(f'native {kind} differs: {s}\nactual={self.e}\nexpected={evidence}')
        return before,after,self.e


def build(root,rom,src):
    if sha(rom)!=read(root/'art/library/map-attributes.json')['rom_sha256']:raise ValueError('wrong ROM')
    probe=Probe(rom);cases=[];archive=bytearray();directory=src/'map-query-routes';directory.mkdir(parents=True,exist_ok=True)
    for kind,index,spec in all_specs():
        before,after,e=probe.run(kind,spec);offset=len(archive);archive.extend(before);archive.extend(after);cases.append(dict(id=f'{kind}.{index:04d}',kind=kind,input=spec,**e,before_sha256=sha(before),after_sha256=sha(after),snapshot_offset=offset,snapshot_actor_count=len(before)//512))
        if (len(cases))%200==0:print(f'MAP_QUERY_ROUTES: {len(cases)} original cases verified',flush=True)
    (directory/'actor-snapshots.bin').write_bytes(archive)
    data=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in DEPENDENCIES},contract=contract(),cases=cases,snapshots_sha256=sha(archive),snapshots_bytes=len(archive),native_code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x58F0,0x5CE8),(0x63F8,0x6410),(0x76EC,0x7860),(0x86EC,0x8846),(0x1F5E4,0x1F6CC))]);data['summary']=summarize(data);return data


def contract():return dict(guard_function=0x80058F0,neighbor_function=0x8008738,object_function=0x80077A8,query_reader=0x801F5E4,snapshot_bytes_per_actor=512,original_object_size_verified=False,
    common_isolated_services=[0x801C874,0x80080EC,0x8020F98,0x8021230],guard_only_stub=0x8008738,neighbor_only_stub=0x80086EC,connected_stubs_exclude_search=True,
    guard_commit_boundary=0x8005BD8,guard_resume_epilogue=0x8005CD8,full_ui_world_commit_verified=False,full_movement_verified=False,official_action_names_assigned=False,demo_changed=False)


def summarize(data):return dict(native_cases=len(data['cases']),kinds=dict(sorted(Counter(c['kind'] for c in data['cases']).items())),queries=sum(len(c['queries']) for c in data['cases']),
    actor_writes=sum(len(c['writes']) for c in data['cases']),service_requests=sum(len(c['service_requests']) for c in data['cases']),object_region_pairs=sum(c['snapshot_actor_count'] for c in data['cases']),snapshot_bytes=data['snapshots_bytes'])


def validate(root,data):
    if data['schema_version']!=1 or data['contract']!=contract() or data['rom_sha256']!=read(root/'art/library/map-attributes.json')['rom_sha256']:raise ValueError('unsupported query-route scope or ROM')
    if data['source_hashes']!={n:digest(root/'art/library'/n) for n in DEPENDENCIES}:raise ValueError('stale query-route dependency')
    specs=all_specs()
    if len(data['cases'])!=len(specs):raise ValueError('incomplete query-route coverage')
    archive=bytearray()
    for c,(kind,index,s) in zip(data['cases'],specs):
        if c['id']!=f'{kind}.{index:04d}' or c['kind']!=kind or c['input']!=s:raise ValueError('wrong query-route input/order')
        before,after,evidence=model(kind,s)
        if any(c.get(k)!=v for k,v in evidence.items()):raise ValueError('native query route/decision/write mismatch')
        if c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after) or c['snapshot_offset']!=len(archive) or c['snapshot_actor_count']!=len(before)//512:raise ValueError('wrong query-route complete snapshots')
        archive.extend(before);archive.extend(after)
    if data['snapshots_sha256']!=sha(archive) or data['snapshots_bytes']!=len(archive) or data['summary']!=summarize(data):raise ValueError('wrong query-route archive/summary')


def report(data):
    s=data['summary'];return f'''# 原地图查询路线、六点检查与动作状态写入

共 {s['native_cases']} 个原生用例，{s['queries']} 次原属性查询，{s['actor_writes']} 次对象区域写入；{s['object_region_pairs']} 对 512 字节受控区域快照逐字节核对。512 字节是测试快照范围，不是确认的原结构大小。

- guard 526 例：标识 0x9A、r1=0 时六点动态属性检查，覆盖全部非零半字节、方向、边界、动态格和外部返回。任一点非零提前结束；六点为零还需对象查询返回 -1。此组 8738 被隔离，未声称完整对象搜索。
- neighbor 144 例：实际执行 8738 与原属性函数，四方向的属性 10 将最终搜索目标从一格换成五格；无效方向返回 -1。最终 86EC 被捕获并返回 42，此组不执行对象副作用。
- connected 80 例：58F0→8738→86EC→77A8 全部执行，八个受控对象，四方向、五标识、启用和范围内外。每例七个原属性查询；0x91/0x94 可能清 +0x88 并发出外部服务请求，列表继续搜索。因此查询本身不是纯布尔判断。
- motion 704 例：+0x94 非零时参数 0/1/2/6/7 可触发原动作字段写入，即使返回 -1。原 63F8/640C/76EC/55E0 实际执行；设置 state=1、action=6、目标图形格 (6,7)、类型 1，复制 +1C 到 +90。+B4=0 还初始化运动起终像素、进度和 +8，+B4=1 保留这些字段。未为状态赋正式剧情动作名称。

## 隔离边界

原地图和世界 getter、外部外部管理器/写入服务由夹具提供。guard/connected 在 5BD8 保存 flag 与候选坐标后跳到原 epilogue，UI/人物/世界提交未执行，不称为完整移动成功。motion 的对象状态写入保留，真实后续动画未执行。完整移动入口 6448/6868、动态占用来源、镜头与出口仍待核对，Demo 未改。

机器记录：[map-query-routes.json](map-query-routes.json)。整理包 `map-query-routes/actor-snapshots.bin` 每例依次保存全部前态和全部后态，每个对象区域 512 字节；索引提供偏移、数量和 SHA。所有原查询保存坐标、动态标志、返回 PC 与返回值，所有写入保存目标偏移、原 PC、宽度和值。
'''


def preview(src,data):
    target=src/'map-query-routes';target.mkdir(parents=True,exist_ok=True);payload=json.dumps(data['cases'],ensure_ascii=False).replace('<','\\u003c')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原地图查询路线</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}pre{white-space:pre-wrap}input{width:360px;padding:8px}select{max-width:100%;width:760px}</style><h1>原地图查询与状态写入</h1><p><a href="../index.html">返回素材库</a> · guard/neighbor 各有隔离搜索服务；connected 实际串联搜索，5BD8 后世界提交仍隔离。非完整移动规则。</p><input id="query" placeholder="guard、neighbor、connected、motion 或输入值"><p id="count"></p><select id="case"></select><p>原坐标查询点：蓝=动态，黄=静态，红=返回 FF；数字为调用顺序和值。十字仅表示输入坐标，不是碰撞框。</p><div id="diagram"></div><pre id="evidence"></pre><script id="data" type="application/json">'+payload+'</script><script>const data=JSON.parse(document.getElementById("data").textContent),$=id=>document.getElementById(id);let selected=[];function diagram(c){if(!c||!c.queries.length){$("diagram").innerHTML="本例没有原地图属性查询";return}const queries=c.queries,anchor=c.kind==="neighbor"?[48,64]:[c.input.x??24,c.input.y??40],xs=[anchor[0],...queries.map(q=>q.x)],ys=[anchor[1],...queries.map(q=>q.y)],left=Math.min(...xs)-8,top=Math.min(...ys)-8,right=Math.max(...xs)+16,bottom=Math.max(...ys)+16,s=4,width=(right-left)*s,height=(bottom-top)*s;let svg=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" style="max-width:100%;background:#242b36">`;for(let x=left;x<=right;x+=8)svg+=`<path d="M ${(x-left)*s} 0 V ${height}" stroke="#394352"/>`;for(let y=top;y<=bottom;y+=8)svg+=`<path d="M 0 ${(y-top)*s} H ${width}" stroke="#394352"/>`;const ax=(anchor[0]-left)*s,ay=(anchor[1]-top)*s;svg+=`<path d="M ${ax-7} ${ay} h 14 M ${ax} ${ay-7} v 14" stroke="white" stroke-width="2"/>`;const seen=new Map();queries.forEach((q,i)=>{const x=(q.x-left)*s,y=(q.y-top)*s,key=q.x+","+q.y,n=seen.get(key)||0;seen.set(key,n+1);const color=q.native_value===255?"#ff8a91":q.dynamic_flag?"#81c5ff":"#ffe39b";svg+=`<circle cx="${x}" cy="${y}" r="${4+n*3}" fill="none" stroke="${color}" stroke-width="2"><title>${i+1}: (${q.x},${q.y}), value=${q.native_value}, dynamic=${q.dynamic_flag}, return=${q.return_pc.toString(16)}</title></circle><text x="${x+7}" y="${y-5+n*14}" fill="${color}" font-size="11">${i+1}:${q.native_value}</text>`});$("diagram").innerHTML=svg+"</svg>"}function show(){const c=selected[$("case").selectedIndex]||null;$("evidence").textContent=JSON.stringify(c,null,2);diagram(c)}function filter(){const q=$("query").value.trim().toLowerCase();selected=data.filter(c=>!q||c.id.includes(q)||JSON.stringify(c.input).toLowerCase().includes(q));$("case").replaceChildren();for(const c of selected){const o=document.createElement("option");o.textContent=c.id+" · "+JSON.stringify(c.input);$("case").append(o)}$("count").textContent=`${selected.length} / ${data.length} 个原生用例`;show()}$("query").addEventListener("input",filter);$("case").onchange=show;filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/map-query-routes.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('MAP-QUERY-ROUTES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale query-route report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('MAP-QUERY-ROUTES.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('MAP_QUERY_ROUTES: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
