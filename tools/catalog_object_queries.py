#!/usr/bin/env python3
"""Preserve original object search effects and their map-selector associations."""
import argparse
from collections import Counter
import itertools
import json
from pathlib import Path
import struct
try:
    from .catalog_people_ui import read,digest
    from .catalog_map_attributes import sha
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_map_attributes import sha
    from investigate_original_gaps import LoaderProbe

ACTORS=[0x2200000,0x2200400,0x2200800]
DEPENDENCIES=('people-ui.json','original-classification.json')


def actor(selector,enabled,extra94,c0=0,center=(6,8)):
    raw=bytearray(0x200)
    for offset,value in [(0x14,48),(0x18,64),(0x48,center[0]),(0x4C,center[1]),(0x88,enabled),(0x8C,selector),(0x94,extra94),(0xC0,c0)]:struct.pack_into('<I',raw,offset,value)
    return bytes(raw)


def bounds_specs():
    return [dict(selector=s,enabled=e,extra94=f,target_tile_xy=[x,y]) for s,e,f,x,y in itertools.product((0,0x9A,0x91,0x92,0x93,0x94,0x95),(0,1),(0,1),range(3,10),range(6,11))]


def list_specs():
    return [dict(selector=s,enabled=e,extra94=f,second_enabled=t,self_index=i,target_tile_xy=list(xy)) for s,e,f,t,i,xy in itertools.product((0,0x9A,0x91,0x94,0x95),(0,1),(0,1),(0,1),range(3),((6,8),(9,10)))]


def bridge_specs():return [dict(selector=s,c0=c) for s,c in itertools.product((0,0x91,0x92,0x93,0x94,0x95,0x9A),(0,1,2,0xffffffff))]


def model_one(config,target):
    selector,enabled,extra=config;x,y=target;inside=4<=x<=8 and 7<=y<=9
    effect=bool(inside and enabled and 0x91<=selector<=0x94)
    hit=bool(inside and enabled and not effect and selector!=0x95 and not extra)
    return hit,effect


def expected(kind,spec):
    if kind=='bridge':
        before=actor(spec['selector'],0,0,spec['c0'],center=(0,0));after=bytearray(before);struct.pack_into('<I',after,0xC0,0)
        calls=[dict(actor=ACTORS[0],selector_id=spec['selector'])] if spec['c0'] else []
        writes=[dict(actor_index=0,offset=0xC0,size=4,value=0,pc=0x8005618)] if spec['c0'] else []
        return before,bytes(after),dict(service_requests=[],selection_requests=calls,writes=writes)
    configs=[(spec['selector'],spec['enabled'],spec['extra94'])] if kind=='bounds' else [(0,1,0),(spec['selector'],spec['enabled'],spec['extra94']),(0,spec['second_enabled'],0)]
    before=b''.join(actor(*c) for c in configs);after=bytearray(before);service_requests=[];writes=[];answer=0xffffffff
    for i,config in enumerate(configs):
        if kind=='list' and i==spec['self_index']:continue
        hit,effect=model_one(config,spec['target_tile_xy'])
        if effect:
            service_requests.append([0x3000400,0x4C,0]);struct.pack_into('<I',after,i*0x200+0x88,0);writes.append(dict(actor_index=i,offset=0x88,size=4,value=0,pc=0x80055EE))
        if hit:answer=0 if kind=='bounds' else i;break
    return before,bytes(after),dict(service_requests=service_requests,selection_requests=[],writes=writes,native_return=answer)


class Probe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.p=p=LoaderProbe(rom);self.service_requests=[];self.selections=[];self.writes=[];self.active_count=0
        def hook(cpu,address,size,unused):
            if address==0x8020F98:cpu.reg_write(p.regs[0],0x3000400)
            elif address==0x8021230:self.service_requests.append([cpu.reg_read(p.regs[i]) for i in range(3)]);cpu.reg_write(p.regs[0],0)
            else:self.selections.append(dict(actor=cpu.reg_read(p.regs[0]),selector_id=cpu.reg_read(p.regs[1])));cpu.reg_write(p.regs[0],0)
            cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        def store(cpu,access,address,size,value,unused):
            for i,start in enumerate(ACTORS[:self.active_count]):
                if start<=address<start+0x200:self.writes.append(dict(actor_index=i,offset=address-start,size=size,value=value,pc=cpu.reg_read(p.pc)));break
        for address in (0x8020F98,0x8021230,0x8003E40):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)

    def run(self,kind,spec):
        before,wanted,evidence=expected(kind,spec);p=self.p;self.active_count=len(before)//0x200
        for i,start in enumerate(ACTORS[:self.active_count]):p.cpu.mem_write(start,before[i*0x200:(i+1)*0x200])
        self.service_requests.clear();self.selections.clear();self.writes.clear()
        if kind=='list':
            p.cpu.mem_write(0x2210000,struct.pack('<4I',3,*ACTORS));p.cpu.mem_write(0x3007000,struct.pack('<I',0xffffffff));p.call(0x80086EC,[0x2210000,spec['self_index'],*spec['target_tile_xy']])
        elif kind=='bounds':p.call(0x80077A8,[ACTORS[0],*spec['target_tile_xy'],0xffffffff])
        else:p.call(0x80055FC,[ACTORS[0]])
        after=b''.join(bytes(p.cpu.mem_read(a,0x200)) for a in ACTORS[:self.active_count]);observed=dict(service_requests=list(self.service_requests),selection_requests=list(self.selections),writes=list(self.writes))
        if kind!='bridge':observed['native_return']=p.cpu.reg_read(p.regs[0])
        if after!=wanted or observed!=evidence:raise ValueError(f'native {kind} result differs: {spec}')
        return before,after,observed


def resource_links(root):
    selectors=read(root/'art/library/people-ui.json')['selectors'];classified={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']};links=[]
    for selector in (0x91,0x92,0x93,0x94,0x95,0x9A):
        rows=[r for r in selectors if r['kind']=='map' and r['selector_id']==selector]
        if len(rows)!=6 or {r['getter_return'] for r in rows}!=set(range(6)) or any(r['status']!='sprite_load_captured' for r in rows):raise ValueError('incomplete graphic selector evidence')
        ids=sorted({r['resource_id'] for r in rows});links.append(dict(selector=selector,existing_selector_cases=rows,resources=[dict(id=i,first_form=classified[i]['extraction_relative_image'],form_count=classified[i]['form_count']) for i in ids],official_identity=None))
    return links


def build(root,rom,src):
    original=read(root/'art/library/people-ui.json')
    if sha(rom)!=original['rom_sha256']:raise ValueError('wrong ROM')
    probe=Probe(rom);directory=src/'object-queries';directory.mkdir(parents=True,exist_ok=True);cases=[];snapshots=bytearray()
    for kind,specs in [('bounds',bounds_specs()),('list',list_specs()),('bridge',bridge_specs())]:
        for index,spec in enumerate(specs):
            before,after,evidence=probe.run(kind,spec);offset=len(snapshots);snapshots.extend(before);snapshots.extend(after)
            cases.append(dict(id=f'{kind}.{index:04d}',kind=kind,input=spec,**evidence,before_sha256=sha(before),after_sha256=sha(after),snapshot_offset=offset,snapshot_actor_count=len(before)//0x200))
        print(f'OBJECT_QUERIES: {kind} {len(specs)} native cases verified',flush=True)
    (directory/'actor-snapshots.bin').write_bytes(snapshots)
    data=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in DEPENDENCIES},contract=contract(),
        native_code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x55E0,0x5678),(0x77A8,0x7860),(0x86EC,0x8738))],cases=cases,resource_links=resource_links(root),snapshots_sha256=sha(snapshots),snapshots_bytes=len(snapshots));data['summary']=summarize(data);return data


def contract():return dict(native_bounds=0x80077A8,native_search=0x80086EC,native_refresh=0x80055FC,source_object_bytes=0x200,cached_tile_center_offsets=[0x48,0x4C],bounds_inclusive_offsets=[-2,2,-1,1],query_argument_filter=0xffffffff,
    isolated_services=[0x8020F98,0x8021230,0x8003E40],snapshot_order='per case, all actors before then all actors after; each actor 0x200 bytes',
    object94_other_argument_branches_verified=False,full_movement_verified=False,world_object_initialization_verified=False,official_names_assigned=False,actual_sprite_recreation_verified=False,demo_changed=False)


def summarize(data):return dict(native_cases=len(data['cases']),kinds=dict(sorted(Counter(c['kind'] for c in data['cases']).items())),service_requests=sum(len(c['service_requests']) for c in data['cases']),actor_writes=sum(len(c['writes']) for c in data['cases']),
    selector_requests=sum(len(c['selection_requests']) for c in data['cases']),linked_selectors=len(data['resource_links']),linked_resources=len({r['id'] for l in data['resource_links'] for r in l['resources']}))


def validate(root,data):
    if data['schema_version']!=1 or data['contract']!=contract() or data['rom_sha256']!=read(root/'art/library/people-ui.json')['rom_sha256']:raise ValueError('unsupported object-query scope or ROM')
    if data['source_hashes']!={n:digest(root/'art/library'/n) for n in DEPENDENCIES}:raise ValueError('stale object-query dependencies')
    expected_cases=[(k,i,s) for k,specs in [('bounds',bounds_specs()),('list',list_specs()),('bridge',bridge_specs())] for i,s in enumerate(specs)]
    if len(data['cases'])!=len(expected_cases):raise ValueError('incomplete object-query coverage')
    snapshots=bytearray()
    for c,(kind,index,spec) in zip(data['cases'],expected_cases):
        if c['id']!=f'{kind}.{index:04d}' or c['kind']!=kind or c['input']!=spec:raise ValueError('wrong object-query input ordering')
        before,after,evidence=expected(kind,spec)
        if any(c.get(k)!=v for k,v in evidence.items()):raise ValueError('native object result/request/write mismatch')
        if c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after) or c['snapshot_offset']!=len(snapshots) or c['snapshot_actor_count']!=len(before)//0x200:raise ValueError('wrong complete object snapshot evidence')
        snapshots.extend(before);snapshots.extend(after)
    if data['snapshots_sha256']!=sha(snapshots) or data['snapshots_bytes']!=len(snapshots):raise ValueError('wrong object snapshot archive')
    if data['resource_links']!=resource_links(root) or data['summary']!=summarize(data):raise ValueError('stale resource association or summary')


def report(data):
    s=data['summary'];return f'''# 原对象检索、状态写入与地图素材关联

原 0x080077A8、0x080086EC 和 0x080055FC 共执行 {s['native_cases']} 个隔离用例：范围检查 980 例、列表检索 240 例、图形选择字段桥接 28 例。所有对象输入/输出 0x200 字节完整核对并集中保存，而非只查看返回值。

- 范围检查使用缓存中心 +0x48/+0x4C，X 包含中心±2，Y 包含中心±1；不是从图像透明轮廓推导的碰撞形状。+0x88=0 时不命中。
- 范围内启用对象标识 0x91–0x94 请求外部外部服务 (0x4C,0)，随后原 0x080055EC 将 +0x88 清零，并返回 -1。0x95 也返回 -1，但没有这次写入。不凭这些分支给对象命名。
- 其他已测标识 +0x94=0 时可返回 0。+0x94 非零、查询参数为 FFFFFFFF 时返回 -1；其他参数触发的动作分支未验证。
- 原列表检索跳过自身，返回首个合格索引；遇到 0x91–0x94 的副作用后继续检索。产生副作用不等于命中。
- 刷新函数在 +0xC0 非零、+0x88=0 的受控对象上把 +0x8C 原样交给地图选择器 0x08003E40，再清 +0xC0。选择器调用本身被隔离，另关联 people-ui.json 已有的六种 getter 输入原生选择记录。

共 {s['service_requests']} 个外部服务请求、{s['actor_writes']} 次对象写入、{s['selector_requests']} 次选择请求，关联 {s['linked_selectors']} 个标识和 {s['linked_resources']} 个现有原素材。

## 限制

外部管理器 0x08020F98、外部服务 0x08021230 和图形选择器请求边界被隔离捕获，未验证完整世界对象初始化、真实地图激活、完整移动或物件正式名称。没有把这些数据直接转成 Windows 阻挡表，Demo 未更改。

整理包 `object-queries/actor-snapshots.bin` 按用例顺序保存全部对象前态、再保存全部后态；单个对象 512 字节，偏移和数量见 [object-queries.json](object-queries.json)。页面可按用例、标识与输入查询，关联的图片均为已有原图。
'''


def preview(src,data):
    from html import escape
    target=src/'object-queries';target.mkdir(parents=True,exist_ok=True);cards=[]
    for l in data['resource_links']:
        cards.append(f'<section><h2>标识 0x{l["selector"]:02X} / {l["selector"]}</h2>'+''.join(f'<figure><img src="../{r["first_form"]}"><figcaption>{escape(r["id"])} · {r["form_count"]} 形态</figcaption></figure>' for r in l['resources'])+'</section>')
    payload=json.dumps(data['cases'],ensure_ascii=False).replace('<','\\u003c');page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原对象检索证据</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}img{image-rendering:pixelated;min-width:76px}section{display:inline-block;padding:12px;vertical-align:top}pre{white-space:pre-wrap}input{width:360px;padding:8px}select{max-width:100%;width:720px}</style><h1>原对象检索与素材关联</h1><p><a href="../index.html">返回素材库</a> · 受控对象与隔离服务；不表示真实地图激活或正式物件名称。</p>'+''.join(cards)+'<hr><input id="query" placeholder="输入 bounds、list、bridge、标识数字或 JSON 输入"><p id="count"></p><select id="case"></select><pre id="evidence"></pre><script id="data" type="application/json">'+payload+'</script><script>const data=JSON.parse(document.getElementById("data").textContent),$=id=>document.getElementById(id);let selected=[];function show(){$("evidence").textContent=JSON.stringify(selected[$("case").selectedIndex]||null,null,2)}function filter(){const q=$("query").value.trim().toLowerCase();selected=data.filter(c=>!q||c.id.includes(q)||JSON.stringify(c.input).toLowerCase().includes(q));$("case").replaceChildren();for(const c of selected){const o=document.createElement("option");o.textContent=c.id+" · "+JSON.stringify(c.input);$("case").append(o)}$("count").textContent=`${selected.length} / ${data.length} 个原生用例`;show()}$("query").addEventListener("input",filter);$("case").onchange=show;filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/object-queries.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('OBJECT-QUERIES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale object-query report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('OBJECT-QUERIES.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('OBJECT_QUERIES: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
