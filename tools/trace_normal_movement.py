#!/usr/bin/env python3
"""Verify original ordinary movement setup, ten-point bounds and connected object searches."""
import argparse,json,struct
from collections import Counter
from pathlib import Path
try:
 from .normal_movement_fixture import ACTORS,CONTEXT,ATTRS,GRID,WORLD,RETURNS,NEIGHBOR_RETURNS,specs,inputs,model
 from .catalog_people_ui import read,digest
 from .catalog_map_attributes import sha
 from .investigate_original_gaps import LoaderProbe
except ImportError:
 from normal_movement_fixture import ACTORS,CONTEXT,ATTRS,GRID,WORLD,RETURNS,NEIGHBOR_RETURNS,specs,inputs,model
 from catalog_people_ui import read,digest
 from catalog_map_attributes import sha
 from investigate_original_gaps import LoaderProbe

DEPENDENCIES=('map-attributes.json','object-queries.json','map-query-routes.json')
FORMATS={'queries':struct.Struct('<iiIII'),'requests':struct.Struct('<IIiiIIi'),'writes':struct.Struct('<BHBII')}
STATE_BYTES=4*512


class Probe:
 def __init__(self,rom):
  from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
  self.p=p=LoaderProbe(rom);self.queries=[];self.requests=[];self.writes=[];self.mmio=[];self.pending=None
  def signed(v):return v if v<0x80000000 else v-0x100000000
  def hook(cpu,address,size,unused):
   if address==0x801F5E4:self.pending=[signed(cpu.reg_read(p.regs[1])),signed(cpu.reg_read(p.regs[2])),cpu.reg_read(p.regs[3]),cpu.reg_read(p.lr)&~1]
   elif address==0x80086EC:self.requests.append([cpu.reg_read(p.regs[0]),cpu.reg_read(p.regs[1]),signed(cpu.reg_read(p.regs[2])),signed(cpu.reg_read(p.regs[3])),int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp),4),'little'),cpu.reg_read(p.lr)&~1])
   elif address in [0x8000000+x for x in NEIGHBOR_RETURNS]:
    if not self.requests or self.requests[-1][5]!=address:raise ValueError('unexpected ordinary object search return')
    self.requests[-1].append(signed(cpu.reg_read(p.regs[0])))
   else:
    if self.pending is None or self.pending[3]!=address:raise ValueError('unexpected ordinary map reader return')
    self.queries.append(self.pending+[cpu.reg_read(p.regs[0])]);self.pending=None
  def store(cpu,access,address,size,value,unused):
   for i,start in enumerate(ACTORS):
    if start<=address<start+512:self.writes.append([i,address-start,size,value,cpu.reg_read(p.pc)]);break
   if 0x4000000<=address<0x4001000:self.mmio.append([address,size,value])
  for a in (0x801F5E4,0x80086EC,*[0x8000000+x for x in RETURNS+NEIGHBOR_RETURNS]):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=a,end=a)
  p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)
  if struct.unpack_from('<I',rom,0x1C878)[0]!=0x30002D8 or struct.unpack_from('<I',rom,0x80F0)[0]!=0x3000008:raise ValueError('wrong original map/world getter globals')
  p.cpu.mem_write(0x30002D8,struct.pack('<I',CONTEXT));p.cpu.mem_write(0x3000008,struct.pack('<I',WORLD))

 def run(self,s):
  p=self.p;actors,raw=inputs(s)
  for address,b in zip(ACTORS,actors):p.cpu.mem_write(address,b)
  world=struct.pack('<IIIII',4,*ACTORS);context=bytearray(0x2000);struct.pack_into('<II',context,0xC3C,192,160);struct.pack_into('<I',context,0xC5C,ATTRS);struct.pack_into('<I',context,0xE10,GRID);dynamic=bytes([s['dynamic']])*256
  p.cpu.mem_write(WORLD,world);p.cpu.mem_write(CONTEXT,bytes(context));p.cpu.mem_write(ATTRS,raw);p.cpu.mem_write(GRID,dynamic);self.queries.clear();self.requests.clear();self.writes.clear();self.mmio.clear();self.pending=None
  before=b''.join(bytes(p.cpu.mem_read(a,512)) for a in ACTORS);p.call(0x8006448,[ACTORS[0],s['direction'],s['speed'],s['collision_check']]);after=b''.join(bytes(p.cpu.mem_read(a,512)) for a in ACTORS);ret=p.cpu.reg_read(p.regs[0]);actual=dict(queries=list(self.queries),requests=list(self.requests),writes=list(self.writes),return_value=ret if ret<0x80000000 else ret-0x100000000)
  wanted_before,wanted,evidence=model(s)
  if before!=wanted_before or after!=wanted or actual!=evidence or self.mmio or self.pending is not None:raise ValueError(f'original normal movement result/state/write mismatch: {s}')
  if any(bytes(p.cpu.mem_read(a,len(b)))!=b for a,b in ((WORLD,world),(CONTEXT,bytes(context)),(ATTRS,raw),(GRID,dynamic),(0x30002D8,struct.pack('<I',CONTEXT)),(0x3000008,struct.pack('<I',WORLD)))):raise ValueError('normal movement changed immutable fixture data')
  if p.allocations or p.transfers or p.palettes:raise ValueError('unexpected allocation or graphics transfer in ordinary setup')
  return before,after,actual


def trace_bytes(kind,records):return b''.join(FORMATS[kind].pack(*r) for r in records)


def contract():return dict(native_entry=0x8006448,native_attribute_reader=0x801F5E4,native_object_search=0x80086EC,native_object_bounds=0x80077A8,
 map_getter_global=0x30002D8,world_getter_global=0x3000008,map_context=CONTEXT,world=WORLD,actors=ACTORS,actor_capture_bytes=512,
 dimensions_native=[192,160],attribute_cells=[24,20],dynamic_grid_fixture_bytes=256,world_self_index=0,world_obstacle_index=3,
 original_getters_executed=True,original_search_and_bounds_executed=True,isolated_native_calls=[],immutable_fixture_regions_checked=True,
 attribute_predicate_scope='only original ordinary setup 6448; not the separate 58F0 selector-9A guard',current_position_advanced=False,
 field34_time_unit_verified=False,full_collision_engine_verified=False,continuous_interpolation_verified=False,actual_scene_reachability_verified=False,mmio_writes_observed=False,demo_changed=False)


def summarize(d):
 lookups={k:{t['id']:t for t in bank} for k,bank in d['traces'].items()}
 return dict(native_cases=len(d['cases']),families=dict(sorted(Counter(c['input']['family'] for c in d['cases']).items())),accepted=sum(c['return_value']==0 for c in d['cases']),rejected=sum(c['return_value']!=0 for c in d['cases']),
 original_queries=sum(len(lookups['queries'][c['trace_ids']['queries']]['records']) for c in d['cases']),original_world_searches=sum(len(lookups['requests'][c['trace_ids']['requests']]['records']) for c in d['cases']),
 original_actor_stores=sum(len(lookups['writes'][c['trace_ids']['writes']]['records']) for c in d['cases']),unique_traces={k:len(v) for k,v in d['traces'].items()})


def build(root,rom,src):
 if sha(rom)!=read(root/'art/library/map-attributes.json')['rom_sha256']:raise ValueError('wrong ROM')
 probe=Probe(rom);cases=[];states=bytearray();traces={k:[] for k in FORMATS};lookups={k:{} for k in FORMATS};archives={k:bytearray() for k in FORMATS};target=src/'normal-movement';target.mkdir(parents=True,exist_ok=True)
 for s in specs():
  before,after,e=probe.run(s);ids={}
  for kind in FORMATS:
   raw=trace_bytes(kind,e[kind]);key=sha(raw)
   if key not in lookups[kind]:
    ident=f'normal.move.{kind}.{len(traces[kind]):04d}';lookups[kind][key]=ident;traces[kind].append(dict(id=ident,records=e[kind],sha256=key,offset=len(archives[kind]),bytes=len(raw)));archives[kind].extend(raw)
   ids[kind]=lookups[kind][key]
  offset=len(states);states.extend(before+after);cases.append(dict(id=f'normal.move.case.{len(cases):04d}',input=s,trace_ids=ids,return_value=e['return_value'],snapshot_offset=offset,before_sha256=sha(before),after_sha256=sha(after)))
  if len(cases)%400==0:print(f'NORMAL_MOVEMENT: {len(cases)} original connected cases verified',flush=True)
 (target/'actor-before-after.bin').write_bytes(states);files={}
 for k,b in archives.items():
  name=f'normal-movement/{k}-traces.bin';(src/name).write_bytes(b);files[k]=dict(file=name,bytes=len(b),sha256=sha(b),record_format=FORMATS[k].format)
 d=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in DEPENDENCIES},contract=contract(),cases=cases,traces=traces,trace_archives=files,
 snapshots=dict(file='normal-movement/actor-before-after.bin',record_stride=STATE_BYTES*2,bytes=len(states),sha256=sha(states)),
 code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x6448,0x6868),(0x72E8,0x73FC),(0x55DC,0x55E0),(0x80EC,0x80F4),(0x1C874,0x1C87C),(0x1F5E4,0x1F684),(0x86EC,0x8738),(0x77A8,0x7860))]);d['summary']=summarize(d);return d


def validate(root,d,src=None):
 if d['schema_version']!=1 or d['rom_sha256']!=read(root/'art/library/map-attributes.json')['rom_sha256'] or d['source_hashes']!={n:digest(root/'art/library'/n) for n in DEPENDENCIES} or d['contract']!=contract():raise ValueError('wrong normal movement source/scope')
 rows=specs();lookups={};archives={};used={k:set() for k in FORMATS};states=bytearray()
 if len(rows)!=len(d['cases']) or set(d['traces'])!=set(FORMATS):raise ValueError('incomplete normal movement cases/traces')
 for kind,bank in d['traces'].items():
  lookups[kind]={};b=bytearray()
  for i,t in enumerate(bank):
   raw=trace_bytes(kind,t['records'])
   if t['id']!=f'normal.move.{kind}.{i:04d}' or t['offset']!=len(b) or t['bytes']!=len(raw) or t['sha256']!=sha(raw):raise ValueError('wrong normal movement original trace')
   lookups[kind][t['id']]=t;b.extend(raw)
  archives[kind]=bytes(b)
  if d['trace_archives'][kind]!=dict(file=f'normal-movement/{kind}-traces.bin',bytes=len(b),sha256=sha(b),record_format=FORMATS[kind].format):raise ValueError('wrong normal movement trace archive')
 for i,(s,c) in enumerate(zip(rows,d['cases'])):
  before,after,e=model(s)
  if c['id']!=f'normal.move.case.{i:04d}' or c['input']!=s or c['return_value']!=e['return_value']:raise ValueError('wrong original normal movement input/decision')
  for kind in FORMATS:
   ident=c['trace_ids'][kind];used[kind].add(ident)
   if ident not in lookups[kind] or lookups[kind][ident]['records']!=e[kind]:raise ValueError('wrong original normal movement query/search/write')
  if c['snapshot_offset']!=len(states) or c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after):raise ValueError('wrong complete normal movement snapshots')
  states.extend(before+after)
 if any(used[k]!=set(lookups[k]) for k in FORMATS) or d['snapshots']!=dict(file='normal-movement/actor-before-after.bin',record_stride=STATE_BYTES*2,bytes=len(states),sha256=sha(states)) or d['summary']!=summarize(d):raise ValueError('wrong normal movement coverage/summary/archive')
 if src:
  if (src/d['snapshots']['file']).read_bytes()!=states:raise ValueError('wrong original normal movement state bytes')
  for k,b in archives.items():
   if (src/d['trace_archives'][k]['file']).read_bytes()!=b:raise ValueError('wrong original normal movement trace bytes')


def report(d):
 s=d['summary'];return f'''# 原普通移动准备与十点边界

实际执行原 6448 普通移动准备、1F5E4 属性读取、86EC 对象检索、77A8 范围查询和 72E8/732C/7370/73B4 目标准备。原 getter 的全局槽位为地图 030002D8、世界列表 03000008；本批无替身调用。

- {s['native_cases']} 个受控用例，接受 {s['accepted']}、拒绝 {s['rejected']}。含全部 16 种属性、单点变化、地图外侧/边缘、动态格值、普通/特殊加载编号、对象 +0 字段、无效方向与原 +34 档位。
- {s['original_queries']} 次原属性查询，每例固定十点：上三点、下三点、右二点、左二点。查询先全部执行；请求方向选择对应组。碰撞检查参数为零时仍查询，原判定忽略阻挡。
- {s['original_world_searches']} 次原对象检索；四对象夹具保留原 self 跳过与目标包围范围。对象 +0 字段为 2/3 时不调用邻近对象检索；其他测试值会查询四邻域。
- 本入口普通编号将值 1、6、9..15 及读者返回的 255 当作阻挡；编号 9A 将值 0、1、9..15、255 当作阻挡，6 在此入口不阻挡。这不同于此前 58F0 的专用六点分支，不能合并为全局通行规则。
- 原 +34 参数索引 0/1/2/3 写入 2/4/16/32，其他测试值保留旧值；时间单位未验证。接受时设置 +40/+44 目标和缓存格，不推进当前 +14/+18。
- {s['original_actor_stores']} 条原对象写入逐项比较位置、宽度、值和 PC。保存四对象完整前后状态 {d['snapshots']['bytes']} 字节，以及去重原查询/检索/写入二进制。世界列表、地图上下文、属性与动态格等只读夹具区保持不变；本批无 MMIO、分配或图形传输。

## 范围与使用

夹具为 24×20 属性单元及四个对象，不是实际场景完整运行。仅验证普通移动准备；尚未推进插值、完整镜头/出口、累计事件和全部碰撞调用方。单位为原字段值，不直接改成 PC 像素或秒。地图图示是十点诊断图，不是翻新素材。Demo 未更改。

机器数据：[normal-movement.json](normal-movement.json)。状态每例前后 {STATE_BYTES*2} 字节，先四个对象各 512 字节前态，再四对象后态；地址与步长见 contract。三种原轨迹逐条格式见 trace_archives。
'''


def preview(src,d):
 target=src/'normal-movement';payload=json.dumps(d,ensure_ascii=False).replace('<','\\u003c')
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原普通移动准备</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}select{max-width:100%;width:950px}pre{white-space:pre-wrap}svg{background:#26303b;border:1px solid #789}</style><h1>原普通移动准备与十点边界</h1><p><a href="../index.html">返回素材库</a> · 四对象受控夹具；原读者/检索/准备函数实际执行，未推进位置插值。</p><input id="query" placeholder="uniform、single_point、boundary、dynamic、controls 或字段"><p id="count"></p><select id="case"></select><p id="decision"></p><div id="diagram"></div><p>红：本入口该值阻挡；金边：请求方向采样组。collision_check=0 时原代码仍查询，但忽略阻挡。</p><pre id="queries"></pre><pre id="evidence"></pre><script id="data" type="application/json">'''+payload+'''</script><script>const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id),bank=Object.fromEntries(Object.entries(data.traces).map(([k,v])=>[k,Object.fromEntries(v.map(t=>[t.id,t]))]));let rows=[];function show(){const c=rows[$('case').selectedIndex];$('evidence').textContent=JSON.stringify(c||null,null,2);if(!c){$('decision').textContent='';$('diagram').innerHTML='';$('queries').textContent='';return}const q=bank.queries[c.trace_ids.queries].records,s=c.input,active=({0:[0,1,2],4:[3,4,5],2:[6,7],6:[8,9]})[s.direction]||[];$('decision').textContent=c.return_value===0?'原入口接受：设置移动目标；当前位置未推进':'原入口拒绝：仍保留已发生的原准备写入';$('queries').textContent=JSON.stringify({queries:q,world_searches:bank.requests[c.trace_ids.requests].records,original_writes:bank.writes[c.trace_ids.writes].records},null,2);$('diagram').innerHTML='<svg viewBox="0 0 270 210" width="400"><rect x="100" y="80" width="80" height="40" fill="#50647b"/>'+q.map((p,i)=>{const x=100+(p[0]-s.x)*5,y=80+(p[1]-s.y)*5,v=p[4],blocked=v===1||v>=9||(s.selector===154?v===0:v===6);return `<circle cx="${x}" cy="${y}" r="13" fill="${blocked?'#c85b69':'#3c8fa8'}" stroke="${active.includes(i)?'#ffd15d':'#b5c5d3'}" stroke-width="3"/><text x="${x}" y="${y+4}" text-anchor="middle" fill="white" font-size="11">${i}:${v}</text>`}).join('')+'<text x="10" y="190" fill="white" font-size="12">原坐标偏移诊断图 · 非实际场景</text></svg>'}function filter(){const q=$('query').value.trim().toLowerCase();rows=data.cases.filter(c=>['uniform','single_point','boundary','dynamic','controls'].includes(q)?c.input.family===q:c.id.toLowerCase().includes(q)||JSON.stringify(c.input).toLowerCase().includes(q));$('case').replaceChildren();for(const c of rows){const o=document.createElement('option');o.textContent=c.id+' · '+JSON.stringify(c.input);$('case').append(o)}$('count').textContent=rows.length+' / '+data.cases.length;show()}$('query').addEventListener('input',filter);$('case').onchange=show;filter();</script></html>'''
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');a=parser.parse_args()
 if a.check and a.rom:parser.error('--check cannot execute ROM')
 if not a.check and not(a.rom and a.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/normal-movement.json';d=read(path) if a.check else build(root,a.rom.read_bytes(),a.src);validate(root,d,a.src);text=report(d)
 if a.check:
  if path.with_name('NORMAL-MOVEMENT.md').read_text(encoding='utf-8')!=text:raise ValueError('stale normal movement report')
 else:
  path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('NORMAL-MOVEMENT.md').write_text(text,encoding='utf-8');preview(a.src,d)
 print('NORMAL_MOVEMENT: PASSED '+json.dumps(d['summary'],sort_keys=True))


if __name__=='__main__':main()
