#!/usr/bin/env python3
"""Preserve original 6868 movement scores, target calls and state changes."""
import argparse,json,struct
from collections import Counter
from pathlib import Path
try:
 from .eight_direction_fixture import Q14,Q4,R8,FUNCTIONS,specs,inputs,model
 from .normal_movement_fixture import ACTORS,CONTEXT,ATTRS,GRID,WORLD
 from .catalog_people_ui import read,digest
 from .catalog_map_attributes import sha
 from .investigate_original_gaps import LoaderProbe
except ImportError:
 from eight_direction_fixture import Q14,Q4,R8,FUNCTIONS,specs,inputs,model
 from normal_movement_fixture import ACTORS,CONTEXT,ATTRS,GRID,WORLD
 from catalog_people_ui import read,digest
 from catalog_map_attributes import sha
 from investigate_original_gaps import LoaderProbe

DEPENDENCIES=('normal-movement.json','map-attributes.json','object-queries.json')
FORMATS={'queries':struct.Struct('<iiIII'),'requests':struct.Struct('<IIiiIIi'),'helpers':struct.Struct('<IIIII'),'writes':struct.Struct('<BHBII')}
STATE_BYTES=4*512


class Probe:
 def __init__(self,rom):
  from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
  from unicorn.arm_const import UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R10
  self.p=p=LoaderProbe(rom);self.queries=[];self.requests=[];self.helpers=[];self.writes=[];self.mmio=[];self.pending=None;self.scores=None
  qreturns={0x8000000+x for x in (*Q14,*Q4[False],*Q4[True])};rreturns={0x8000000+x for x in R8}
  def signed(v):return v if v<0x80000000 else v-0x100000000
  def hook(cpu,address,size,unused):
   if address==0x801F5E4:self.pending=[signed(cpu.reg_read(p.regs[1])),signed(cpu.reg_read(p.regs[2])),cpu.reg_read(p.regs[3]),cpu.reg_read(p.lr)&~1]
   elif address==0x80086EC:self.requests.append([cpu.reg_read(p.regs[0]),cpu.reg_read(p.regs[1]),signed(cpu.reg_read(p.regs[2])),signed(cpu.reg_read(p.regs[3])),int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp),4),'little'),cpu.reg_read(p.lr)&~1])
   elif address==0x8006F4A:
    sp=cpu.reg_read(p.sp);word=lambda o:int.from_bytes(cpu.mem_read(sp+o,4),'little');self.scores=[word(0x10),cpu.reg_read(UC_ARM_REG_R10),cpu.reg_read(UC_ARM_REG_R5),cpu.reg_read(UC_ARM_REG_R4),word(0x14),word(0x18),word(0x1C),word(0x20)]
   elif address in qreturns:
    if self.pending is None or self.pending[3]!=address:raise ValueError('unexpected eight-direction attribute return')
    self.queries.append(self.pending+[cpu.reg_read(p.regs[0])]);self.pending=None
   elif address in rreturns:
    if not self.requests or self.requests[-1][5]!=address:raise ValueError('unexpected eight-direction object search return')
    self.requests[-1].append(signed(cpu.reg_read(p.regs[0])))
   else:self.helpers.append(dict(function=address,args=[cpu.reg_read(r) for r in p.regs]))
  def store(cpu,access,address,size,value,unused):
   for i,start in enumerate(ACTORS):
    if start<=address<start+512:self.writes.append([i,address-start,size,value,cpu.reg_read(p.pc)]);break
   if 0x4000000<=address<0x4001000:self.mmio.append([address,size,value])
  for a in (0x801F5E4,0x80086EC,0x8006F4A,*sorted(qreturns|rreturns),*FUNCTIONS.values()):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=a,end=a)
  p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)
  if struct.unpack_from('<I',rom,0x1C878)[0]!=0x30002D8 or struct.unpack_from('<I',rom,0x80F0)[0]!=0x3000008:raise ValueError('wrong eight-direction getter globals')
  p.cpu.mem_write(0x30002D8,struct.pack('<I',CONTEXT));p.cpu.mem_write(0x3000008,struct.pack('<I',WORLD))

 def run(self,s):
  p=self.p;actors,raw=inputs(s)
  for address,b in zip(ACTORS,actors):p.cpu.mem_write(address,b)
  world=struct.pack('<IIIII',4,*ACTORS);context=bytearray(0x2000);struct.pack_into('<II',context,0xC3C,192,160);struct.pack_into('<I',context,0xC5C,ATTRS);struct.pack_into('<I',context,0xE10,GRID);dynamic=bytes([s['dynamic']])*256
  p.cpu.mem_write(WORLD,world);p.cpu.mem_write(CONTEXT,bytes(context));p.cpu.mem_write(ATTRS,raw);p.cpu.mem_write(GRID,dynamic);self.queries.clear();self.requests.clear();self.helpers.clear();self.writes.clear();self.mmio.clear();self.pending=None;self.scores=None
  before=b''.join(bytes(p.cpu.mem_read(a,512)) for a in ACTORS);p.call(0x8006868,[ACTORS[0],s['direction'],s['speed'],s['step_mode']]);after=b''.join(bytes(p.cpu.mem_read(a,512)) for a in ACTORS);actual=dict(queries=list(self.queries),requests=list(self.requests),helpers=list(self.helpers),writes=list(self.writes),native_scores=self.scores,native_return=p.cpu.reg_read(p.regs[0]));a,b,e=model(s)
  if before!=a or after!=b or actual!=e or self.mmio or self.pending is not None:raise ValueError(f'original eight-direction model/state differs: {s}\nactual={actual}\nexpected={e}')
  if any(bytes(p.cpu.mem_read(address,len(blob)))!=blob for address,blob in ((WORLD,world),(CONTEXT,bytes(context)),(ATTRS,raw),(GRID,dynamic),(0x30002D8,struct.pack('<I',CONTEXT)),(0x3000008,struct.pack('<I',WORLD)))):raise ValueError('eight-direction changed immutable fixture region')
  if p.allocations or p.transfers or p.palettes:raise ValueError('unexpected eight-direction allocation/graphics transfer')
  return before,after,actual


def records(e,kind):return [[h['function'],*h['args']] for h in e[kind]] if kind=='helpers' else e[kind]
def trace_bytes(kind,rows):return b''.join(FORMATS[kind].pack(*r) for r in rows)


def contract():return dict(native_entry=0x8006868,native_score_boundary=0x8006F4A,score_order=['N','S','E','W','NE','NW','SE','SW'],helper_entries={str(k):v for k,v in FUNCTIONS.items()},
 map_getter_global=0x30002D8,world_getter_global=0x3000008,map_context=CONTEXT,world=WORLD,actors=ACTORS,actor_capture_bytes=512,attribute_cells=[24,20],dynamic_fixture_bytes=256,
 original_getters_readers_searches_helpers_executed=True,isolated_native_calls=[],helper_register_words_unsigned=True,queries_coordinates_signed=True,raw_return_is_movement_success=False,
 target_prepared_definition='at least one original target helper was entered',current_position_advanced=False,field34_time_unit_verified=False,continuous_interpolation_verified=False,
 full_collision_engine_verified=False,actual_scene_reachability_verified=False,immutable_fixture_regions_checked=True,mmio_writes_observed=False,demo_changed=False)


def summarize(d):
 banks={k:{t['id']:t for t in v} for k,v in d['traces'].items()}
 return dict(native_cases=len(d['cases']),families=dict(sorted(Counter(c['input']['family'] for c in d['cases']).items())),native_return_counts=dict(sorted(Counter(str(c['native_return']) for c in d['cases']).items())),
  target_prepared=sum(c['target_prepared'] for c in d['cases']),return_one_without_target=sum(c['native_return']==1 and not c['target_prepared'] for c in d['cases']),
  original_queries=sum(len(banks['queries'][c['trace_ids']['queries']]['records']) for c in d['cases']),original_world_searches=sum(len(banks['requests'][c['trace_ids']['requests']]['records']) for c in d['cases']),
  original_target_helper_calls=sum(len(banks['helpers'][c['trace_ids']['helpers']]['records']) for c in d['cases']),original_actor_stores=sum(len(banks['writes'][c['trace_ids']['writes']]['records']) for c in d['cases']),unique_traces={k:len(v) for k,v in d['traces'].items()})


def build(root,rom,src):
 if sha(rom)!=read(root/'art/library/map-attributes.json')['rom_sha256']:raise ValueError('wrong ROM')
 probe=Probe(rom);cases=[];states=bytearray();traces={k:[] for k in FORMATS};lookup={k:{} for k in FORMATS};archives={k:bytearray() for k in FORMATS};target=src/'eight-direction-movement';target.mkdir(parents=True,exist_ok=True)
 for s in specs():
  before,after,e=probe.run(s);ids={}
  for kind in FORMATS:
   rows=records(e,kind);raw=trace_bytes(kind,rows);key=sha(raw)
   if key not in lookup[kind]:
    ident=f'eight.move.{kind}.{len(traces[kind]):04d}';lookup[kind][key]=ident;traces[kind].append(dict(id=ident,records=rows,sha256=key,offset=len(archives[kind]),bytes=len(raw)));archives[kind].extend(raw)
   ids[kind]=lookup[kind][key]
  offset=len(states);states.extend(before+after);cases.append(dict(id=f'eight.move.case.{len(cases):04d}',input=s,trace_ids=ids,native_scores=e['native_scores'],native_return=e['native_return'],target_prepared=bool(e['helpers']),snapshot_offset=offset,before_sha256=sha(before),after_sha256=sha(after)))
  if len(cases)%400==0:print(f'EIGHT_DIRECTION_MOVEMENT: {len(cases)} original score/target/state cases verified',flush=True)
 (target/'actor-before-after.bin').write_bytes(states);files={}
 for k,b in archives.items():
  name=f'eight-direction-movement/{k}-traces.bin';(src/name).write_bytes(b);files[k]=dict(file=name,bytes=len(b),sha256=sha(b),record_format=FORMATS[k].format)
 d=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in DEPENDENCIES},contract=contract(),cases=cases,traces=traces,trace_archives=files,snapshots=dict(file='eight-direction-movement/actor-before-after.bin',record_stride=STATE_BYTES*2,bytes=len(states),sha256=sha(states)),
  code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x6868,0x752C),(0x55DC,0x55E0),(0x80EC,0x80F4),(0x1C874,0x1C87C),(0x1F5E4,0x1F684),(0x86EC,0x8738),(0x77A8,0x7860))]);d['summary']=summarize(d);return d


def validate(root,d,src=None):
 if d['schema_version']!=1 or d['rom_sha256']!=read(root/'art/library/map-attributes.json')['rom_sha256'] or d['source_hashes']!={n:digest(root/'art/library'/n) for n in DEPENDENCIES} or d['contract']!=contract():raise ValueError('wrong eight-direction source/scope')
 rows=specs();banks={};archives={};used={k:set() for k in FORMATS};states=bytearray()
 if len(rows)!=len(d['cases']) or set(d['traces'])!=set(FORMATS):raise ValueError('incomplete eight-direction cases/traces')
 for k,bank in d['traces'].items():
  banks[k]={};blob=bytearray()
  for i,t in enumerate(bank):
   raw=trace_bytes(k,t['records'])
   if t['id']!=f'eight.move.{k}.{i:04d}' or t['offset']!=len(blob) or t['bytes']!=len(raw) or t['sha256']!=sha(raw):raise ValueError('wrong original eight-direction trace')
   banks[k][t['id']]=t;blob.extend(raw)
  archives[k]=bytes(blob)
  if d['trace_archives'][k]!=dict(file=f'eight-direction-movement/{k}-traces.bin',bytes=len(blob),sha256=sha(blob),record_format=FORMATS[k].format):raise ValueError('wrong eight-direction trace archive')
 for i,(s,c) in enumerate(zip(rows,d['cases'])):
  before,after,e=model(s)
  if c['id']!=f'eight.move.case.{i:04d}' or c['input']!=s or c['native_scores']!=e['native_scores'] or c['native_return']!=e['native_return'] or c['target_prepared']!=bool(e['helpers']):raise ValueError('wrong original eight-direction input/score/target')
  for k in FORMATS:
   ident=c['trace_ids'][k];used[k].add(ident)
   if ident not in banks[k] or banks[k][ident]['records']!=records(e,k):raise ValueError('wrong original eight-direction query/search/helper/write')
  if c['snapshot_offset']!=len(states) or c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after):raise ValueError('wrong complete eight-direction snapshots')
  states.extend(before+after)
 if any(used[k]!=set(banks[k]) for k in FORMATS) or d['snapshots']!=dict(file='eight-direction-movement/actor-before-after.bin',record_stride=STATE_BYTES*2,bytes=len(states),sha256=sha(states)) or d['summary']!=summarize(d):raise ValueError('wrong eight-direction coverage/archive/summary')
 if src:
  if (src/d['snapshots']['file']).read_bytes()!=states:raise ValueError('wrong eight-direction native state bytes')
  for k,b in archives.items():
   if (src/d['trace_archives'][k]['file']).read_bytes()!=b:raise ValueError('wrong eight-direction native trace bytes')


def report(d):
 s=d['summary'];return f'''# 原八方向、边角调整与目标准备

原入口 6868 与 6448 参数意义不同。本批实际执行 {s['native_cases']} 个受控用例，读取原 6F4A 边界的 N/S/E/W/NE/NW/SE/SW 八个分数，同时核对属性查询、对象检索、目标辅助调用、原写入和四对象完整状态。没有隔离调用。

- 共 {s['original_queries']} 次原属性读取、{s['original_world_searches']} 次原对象检索、{s['original_target_helper_calls']} 次原目标辅助调用、{s['original_actor_stores']} 条原对象写入。
- R3=0 的测试路径读取十四点并在对象 +0 非 2/3 时查询八邻域；上下三点按 1/2/4 组合，左右两点按 1/2 组合，对象命中叠加 100，边角另有查询。原分数逐次与独立分支模型一致。
- R3 非零的测试路径读取四点，不查对象列表。+AC=0 时仅按返回 255 阻挡；+AC 非零时使用本入口普通/9A 属性判定。测试值不是全局通行规则。
- 清空属性下，R3=0 的目标偏移为各轴 8 原单位，可进入八方向辅助函数；R3=1 的基本方向目标偏移为横 24、纵 16，并按原分支改变 +34。原辅助中的缓存格更新仍按其自身规则保留，未强行与目标偏移换算。
- 单点/多点阻挡与非对称对象偏移验证了原边角调整，旧 +1C 值会影响斜向回退和朝向保留。在 6F6E 分支、目标辅助调用之前，本入口参数索引 0/1/2 写入 +34 为 2/4/16，3/FFFFFFFF 不在该处分配新值；后续延展辅助仍可按原值倍增。不沿用 6448 的第四档。
- 有 {s['return_one_without_target']} 个用例原返回 1，但没有进入目标辅助函数。原返回值单独记录；target_prepared 仅表示观察到原目标辅助调用，不能把返回值直接当成移动成功。
- 保存 {d['snapshots']['bytes']} 字节四对象完整前后状态及去重原轨迹。当前 +14/+18 未推进；只读夹具区保持原字节，无 MMIO、分配或图形传输。

## 范围与文件

仍是 24×20 属性单元、四对象及受控字段，不是完整剧情、实时插值、镜头或全部碰撞引擎。字段与坐标保持原单位，+34 时间单位未验证。输入 occupant=3 表示启用第 3 对象，具体命中由原包围范围及偏移决定。查询坐标有符号，辅助函数四个参数保留原无符号寄存器字，例如原 x=-1 对应 FFFFFFFF；不修改原字段以凑模型。

机器数据：[eight-direction-movement.json](eight-direction-movement.json)。每例状态前后 {STATE_BYTES*2} 字节；先四对象各 512 字节前态，再四对象后态。四种轨迹的逐条格式见 trace_archives。诊断图不是实际场景翻新图，Demo 未更改。
'''


def preview(src,d):
 target=src/'eight-direction-movement';payload=json.dumps(d,ensure_ascii=False).replace('<','\\u003c')
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原八方向与边角准备</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}select{max-width:100%;width:1100px}pre{white-space:pre-wrap}svg{background:#26303b;border:1px solid #789}</style><h1>原八方向、边角调整与目标准备</h1><p><a href="../index.html">返回素材库</a> · 原分数、辅助调用与状态；原返回 1 可能没有目标，未推进当前位置。</p><input id="query" placeholder="用例编号、uniform、single_point、point_masks、occupancy、boundary、dynamic、controls"><p id="count"></p><select id="case"></select><p id="decision"></p><div id="diagram"></div><pre id="scores"></pre><pre id="calls"></pre><pre id="evidence"></pre><script id="data" type="application/json">'''+payload+'''</script><script>const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id),bank=Object.fromEntries(Object.entries(data.traces).map(([k,v])=>[k,Object.fromEntries(v.map(t=>[t.id,t]))])),families=Object.keys(data.summary.families);let rows=[];function show(){const c=rows[$('case').selectedIndex];$('evidence').textContent=JSON.stringify(c||null,null,2);if(!c){for(const k of ['decision','scores','calls'])$(k).textContent='';$('diagram').innerHTML='';return}const s=c.input,q=bank.queries[c.trace_ids.queries].records;$('decision').textContent=`原返回 ${c.native_return} · ${c.target_prepared?'观察到目标辅助调用；当前位置未推进':'没有目标辅助调用'}`;$('scores').textContent=JSON.stringify(Object.fromEntries(data.contract.score_order.map((k,i)=>[k,c.native_scores[i]])),null,2);$('calls').textContent=JSON.stringify({queries:q,searches:bank.requests[c.trace_ids.requests].records,target_calls:bank.helpers[c.trace_ids.helpers].records,original_writes:bank.writes[c.trace_ids.writes].records},null,2);$('diagram').innerHTML='<svg viewBox="0 0 330 240" width="440"><rect x="145" y="105" width="80" height="40" fill="#50647b"/>'+q.map((p,i)=>{const x=145+(p[0]-s.x)*5,y=105+(p[1]-s.y)*5,v=p[4],b=s.step_mode&&!s.field_ac?v===255:v===1||v>=9||(s.selector===154?v===0:v===6);return `<circle cx="${x}" cy="${y}" r="12" fill="${b?'#c85b69':'#3c8fa8'}" stroke="#b5c5d3"/><text x="${x}" y="${y+4}" text-anchor="middle" fill="white" font-size="10">${i}:${v}</text>`}).join('')+'<text x="10" y="225" fill="white" font-size="12">原坐标偏移诊断图 · 非实际场景</text></svg>'}function filter(){const q=$('query').value.trim().toLowerCase();rows=data.cases.filter(c=>families.includes(q)?c.input.family===q:c.id.toLowerCase().includes(q)||JSON.stringify(c.input).toLowerCase().includes(q));$('case').replaceChildren();for(const c of rows){const o=document.createElement('option');o.textContent=c.id+' · '+JSON.stringify(c.input);$('case').append(o)}$('count').textContent=rows.length+' / '+data.cases.length;show()}$('query').addEventListener('input',filter);$('case').onchange=show;filter();</script></html>'''
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');a=parser.parse_args()
 if a.check and a.rom:parser.error('--check cannot execute ROM')
 if not a.check and not(a.rom and a.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/eight-direction-movement.json';d=read(path) if a.check else build(root,a.rom.read_bytes(),a.src);validate(root,d,a.src);text=report(d)
 if a.check:
  if path.with_name('EIGHT-DIRECTION-MOVEMENT.md').read_text(encoding='utf-8')!=text:raise ValueError('stale eight-direction report')
 else:
  path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('EIGHT-DIRECTION-MOVEMENT.md').write_text(text,encoding='utf-8');preview(a.src,d)
 print('EIGHT_DIRECTION_MOVEMENT: PASSED '+json.dumps(d['summary'],sort_keys=True))


if __name__=='__main__':main()
