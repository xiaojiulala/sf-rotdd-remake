#!/usr/bin/env python3
"""Link original script audio commands to bounded native VM routing evidence."""
import argparse,json,struct
from collections import Counter
from pathlib import Path
try:
 from .catalog_audio_index import Probe,MANAGER,expected,read,digest,sha
 from .trace_scene_events import parse_script,trace_contexts,literal,source,SCRIPT_OFFSET,SCRIPT_SIZE
except ImportError:
 from catalog_audio_index import Probe,MANAGER,expected,read,digest,sha
 from trace_scene_events import parse_script,trace_contexts,literal,source,SCRIPT_OFFSET,SCRIPT_SIZE

OPS=(116,117,118,176,177)
CONTEXT=0x2400000
SAVED=0x50C
REGION_BYTES=48+2048


def link(audio,op,value):
 if op in (116,117):
  kind='music' if op==116 else 'effect'
  if value==(34 if op==116 else 87):return dict(kind=kind+'_control',header_id=None)
  row=audio['tables'][kind+'_wrapper']['records'][value]
  return dict(kind=kind,header_id=f"audio.header.{row['header_rom_offset']:08X}")
 return dict(kind={118:'effect_enable_state',176:'save_current_music_id',177:'restore_saved_music_id'}[op],header_id=None)


def model(audio,op,value,manager=None,context=None):
 before=bytearray(manager) if manager is not None else bytearray(48)
 if manager is None:struct.pack_into('<I',before,4,0 if op==117 else 0xFFFFFFFF);struct.pack_into('<I',before,8,1)
 ctx=bytearray(context) if context is not None else bytearray(2048)
 if context is None:struct.pack_into('<I',ctx,SAVED,20)
 struct.pack_into('<I',ctx,0x20,op);struct.pack_into('<I',ctx,0x28,value or 0)
 wanted=bytearray(before);wantedctx=bytearray(ctx);events=[];stores=[];ctxstores=[]
 if op in (116,117,177):
  ident=struct.unpack_from('<I',ctx,SAVED)[0] if op==177 else value;kind='effect' if op==117 else 'music';enabled=struct.unpack_from('<I',before,8)[0];cached=struct.unpack_from('<I',before,4)[0]
  spec=dict(id=ident,enabled=enabled,channel=0) if kind=='effect' else dict(id=ident,cached=cached==ident,enabled=enabled)
  _,_,e=expected(audio['tables'],kind,spec);events=e['events'];stores=e['writes']
  for w in stores:wanted[w['offset']:w['offset']+w['size']]=w['value'].to_bytes(w['size'],'little')
 elif op==118:struct.pack_into('<I',wanted,8,value);stores=[dict(offset=8,size=4,value=value,pc=0x8021370)]
 elif op==176:
  saved=struct.unpack_from('<I',before,4)[0];struct.pack_into('<I',wantedctx,SAVED,saved);ctxstores=[dict(offset=SAVED,size=4,value=saved,pc=0x800E228)]
 return bytes(before)+bytes(ctx),bytes(wanted)+bytes(wantedctx),dict(events=events,manager_writes=stores,context_writes=ctxstores,return_value=1)


def native_cases(rom,audio,specs,connected=False):
 from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
 probe=Probe(rom);p=probe.p;writes=[];rows=[];states=bytearray()
 getter=struct.unpack_from('<I',rom,0x20FA0)[0]
 if getter!=0x30002E0 or struct.unpack_from('<I',rom,0xE248)[0]!=SAVED:raise ValueError('unexpected original VM audio anchors')
 p.cpu.mem_write(getter,struct.pack('<I',MANAGER))
 def ctor(cpu,address,size,unused):cpu.reg_write(p.pc,cpu.reg_read(p.lr))
 def store(cpu,access,address,size,value,unused):
  if CONTEXT<=address<CONTEXT+2048:writes.append(dict(offset=address-CONTEXT,size=size,value=value,pc=cpu.reg_read(p.pc)))
 p.cpu.hook_add(UC_HOOK_CODE,ctor,begin=0x8038434,end=0x8038434);p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)
 for recipe,group in enumerate(specs if connected else [[s] for s in specs]):
  manager=None;context=None
  for step,(op,value) in enumerate(group):
   before,wanted,evidence=model(audio,op,value,manager,context);p.cpu.mem_write(MANAGER,before[:48]);p.cpu.mem_write(CONTEXT,before[48:]);probe.events.clear();probe.writes.clear();writes.clear();probe.active=True
   try:p.call(0x800C64C,[CONTEXT])
   finally:probe.active=False
   after=bytes(p.cpu.mem_read(MANAGER,48))+bytes(p.cpu.mem_read(CONTEXT,2048));actual=dict(events=list(probe.events),manager_writes=list(probe.writes),context_writes=list(writes),return_value=p.cpu.reg_read(p.regs[0]))
   if after!=wanted or actual!=evidence:raise ValueError(f'original VM audio dispatch differs: {op},{value}')
   offset=len(states);states.extend(before+after);row=dict(opcode=op,argument=value,**actual,snapshot_offset=offset,before_sha256=sha(before),after_sha256=sha(after))
   if connected:row.update(recipe=recipe,step=step);manager=after[:48];context=after[48:]
   rows.append(row)
 return rows,bytes(states)


def recipes():return [[[116,4],[176,None],[116,8],[177,None]],[[116,34],[176,None],[116,4],[177,None]],[[118,0],[117,53],[118,1],[117,53],[117,87]]]


def contract():return dict(opcodes=list(OPS),continuous_recipes=recipes(),observed_command_counts={'116':395,'117':317,'118':2,'176':36,'177':34},vm_entry=0x800C64C,dispatch_table=0xC690,manager_getter_global=0x30002E0,manager=MANAGER,context=CONTEXT,saved_music_offset=SAVED,
 fixture_saved_music_id=20,fixture_effect_enabled=1,fixture_music_cache_miss=True,effect_channel=0,string_constructors_isolated=True,
 isolated_calls=[0x8038434,0x8072E14,0x8072EF8,0x80211C4,0x802117C,0x80212F4],original_getter_executed=True,original_wrappers_executed=True,
 original_save_query_executed=True,original_effect_enable_store_executed=True,runtime_reachability_verified=False,full_story_execution_verified=False,audio_rendered=False,demo_changed=False)


def summarize(d):return dict(script_commands=len(d['commands']),opcodes=dict(sorted(Counter(str(r['opcode']) for r in d['commands']).items())),native_cases=len(d['native_cases']),continuous_steps=len(d['continuous_cases']),continuous_recipes=len(recipes()),
 commands_with_map_candidates=sum(bool(r['contexts']) for r in d['commands']),context_candidates=sum(len(r['contexts']) for r in d['commands']),
 base_map_selectors=len({c['base_selector_id'] for r in d['commands'] for c in r['contexts']}),linked_headers=len({r['link']['header_id'] for r in d['commands'] if r['link']['header_id']}),
 music_control_requests=sum(r['link']['kind']=='music_control' for r in d['commands']),effect_control_requests=sum(r['link']['kind']=='effect_control' for r in d['commands']))


def build(root,rom,src):
 audio=read(root/'art/library/audio-index.json')
 if sha(rom)!=audio['rom_sha256']:raise ValueError('wrong ROM')
 raw=rom[SCRIPT_OFFSET:SCRIPT_OFFSET+SCRIPT_SIZE];records,labels,conditional,after_true=parse_script(raw,SCRIPT_OFFSET);contexts,analysis=trace_contexts(records,labels,conditional,after_true,observed_opcodes=OPS);rows=[]
 for i,r in enumerate(records):
  if r['opcode'] not in OPS:continue
  value=literal(r['arguments'][0]) if r['arguments'] else None;candidates=[]
  for c in contexts.get(i,{}).values():
   b=records[c['base_line_index']];candidates.append(dict(base_selector_id=literal(b['arguments'][0]),base_load_line=b['line'],auxiliary_selector_ids=[literal(records[a]['arguments'][0]) for a in c['auxiliary_line_indices']],evidence=c['evidence'],witness_lines=c['witness_lines'],runtime_reachability_verified=False))
  rows.append(dict(id=f"audio.event.line.{r['line']:05d}",**source(r),opcode=r['opcode'],argument=value,link=link(audio,r['opcode'],value),contexts=candidates))
 specs=sorted({(r['opcode'],r['argument']) for r in rows});cases,states=native_cases(rom,audio,specs);continuous,continuous_states=native_cases(rom,audio,recipes(),connected=True);target=src/'audio-events';target.mkdir(parents=True,exist_ok=True);(target/'main-event-script.txt').write_bytes(raw);(target/'state-before-after.bin').write_bytes(states);(target/'continuous-before-after.bin').write_bytes(continuous_states)
 table=rom[0xC690:0xC690+206*4];(target/'dispatch-table.bin').write_bytes(table)
 d=dict(schema_version=1,rom_sha256=sha(rom),audio_index_sha256=digest(root/'art/library/audio-index.json'),scene_events_sha256=digest(root/'art/library/scene-events.json'),contract=contract(),commands=rows,native_cases=cases,continuous_cases=continuous,analysis=analysis,
  continuous_snapshots=dict(file='audio-events/continuous-before-after.bin',record_stride=REGION_BYTES*2,bytes=len(continuous_states),sha256=sha(continuous_states)),
  dispatch_table=dict(file='audio-events/dispatch-table.bin',rom_offset=0xC690,bytes=len(table),raw_hex=table.hex(),sha256=sha(table)),
 script=dict(file='audio-events/main-event-script.txt',rom_offset=SCRIPT_OFFSET,size=SCRIPT_SIZE,sha256=sha(raw),labels=len(labels)),snapshots=dict(file='audio-events/state-before-after.bin',record_stride=REGION_BYTES*2,bytes=len(states),sha256=sha(states)),
 code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0xC64C,0xC690),(0xE1F0,0xE24C),(0x20F98,0x20FA4),(0x2122C,0x21230),(0x21370,0x21374))]);d['summary']=summarize(d);return d


def validate(root,d,src=None):
 audio=read(root/'art/library/audio-index.json');scene=read(root/'art/library/scene-events.json');header_ids={h['id'] for h in audio['tables']['headers']}
 if d['schema_version']!=1 or d['rom_sha256']!=audio['rom_sha256'] or d['audio_index_sha256']!=digest(root/'art/library/audio-index.json') or d['scene_events_sha256']!=digest(root/'art/library/scene-events.json') or d['contract']!=contract():raise ValueError('wrong audio event scope/source')
 if d['script']['file']!='audio-events/main-event-script.txt' or {k:v for k,v in d['script'].items() if k!='file'}!=scene['script']:raise ValueError('wrong original event script')
 if dict(Counter(str(r['opcode']) for r in d['commands']))!=contract()['observed_command_counts']:raise ValueError('incomplete original audio command coverage')
 table=d['dispatch_table'];raw=bytes.fromhex(table['raw_hex'])
 if table!=dict(file='audio-events/dispatch-table.bin',rom_offset=0xC690,bytes=824,raw_hex=raw.hex(),sha256=sha(raw)) or len(raw)!=824 or any(struct.unpack_from('<I',raw,op*4)[0]!=pc for op,pc in ((116,0x800E1F0),(117,0x800E1FE),(118,0x800E20E),(176,0x800E21C),(177,0x800E234))):raise ValueError('wrong original audio dispatch table')
 specs=sorted({(r['opcode'],r['argument']) for r in d['commands']});states=bytearray();previous=0
 if len(specs)!=len(d['native_cases']):raise ValueError('incomplete VM audio cases')
 for r in d['commands']:
  op=r['opcode'];value=r['argument'];parts=r['text'].split();want=literal(parts[1].rstrip(',')) if len(parts)>1 else None
  if op not in OPS or parts[0]!=str(op) or value!=want or r['line']<=previous or r['id']!=f"audio.event.line.{r['line']:05d}" or r['link']!=link(audio,op,value):raise ValueError('wrong audio event line or header link')
  previous=r['line']
  if r['link']['header_id'] is not None and r['link']['header_id'] not in header_ids:raise ValueError('unknown audio event header')
  for c in r['contexts']:
   if c['runtime_reachability_verified'] is not False or c['evidence'] not in ('script_control_flow_witness','registration_context_candidate') or not 0<=c['base_selector_id']<117 or c['base_load_line']<=0:raise ValueError('wrong map context scope')
 for (op,value),c in zip(specs,d['native_cases']):
  before,after,e=model(audio,op,value)
  if c['opcode']!=op or c['argument']!=value or any(c.get(k)!=v for k,v in e.items()) or c['snapshot_offset']!=len(states) or c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after):raise ValueError('wrong original VM audio result/state')
  states.extend(before+after)
 if d['snapshots']!=dict(file='audio-events/state-before-after.bin',record_stride=REGION_BYTES*2,bytes=len(states),sha256=sha(states)) or d['summary']!=summarize(d):raise ValueError('wrong VM audio archive/summary')
 continuous=bytearray();index=0
 for recipe,group in enumerate(recipes()):
  manager=None;context=None
  for step,(op,value) in enumerate(group):
   if index>=len(d['continuous_cases']):raise ValueError('missing continuous VM audio step')
   c=d['continuous_cases'][index];before,after,e=model(audio,op,value,manager,context)
   if c['recipe']!=recipe or c['step']!=step or c['opcode']!=op or c['argument']!=value or any(c.get(k)!=v for k,v in e.items()) or c['snapshot_offset']!=len(continuous) or c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after):raise ValueError('wrong continuous VM audio state/result')
   continuous.extend(before+after);manager=after[:48];context=after[48:];index+=1
 if len(d['continuous_cases'])!=index or d['continuous_snapshots']!=dict(file='audio-events/continuous-before-after.bin',record_stride=REGION_BYTES*2,bytes=len(continuous),sha256=sha(continuous)):raise ValueError('wrong continuous VM audio archive')
 if src:
  if (src/d['continuous_snapshots']['file']).read_bytes()!=continuous:raise ValueError('wrong continuous VM audio bytes')
  if (src/table['file']).read_bytes()!=bytes.fromhex(table['raw_hex']):raise ValueError('wrong source dispatch bytes')
  if (src/d['snapshots']['file']).read_bytes()!=states:raise ValueError('wrong complete VM audio states')
  raw=(src/d['script']['file']).read_bytes()
  if len(raw)!=SCRIPT_SIZE or sha(raw)!=d['script']['sha256']:raise ValueError('wrong source event script bytes')
  lines=raw.splitlines();offsets=[];offset=SCRIPT_OFFSET
  for line in raw.splitlines(keepends=True):offsets.append(offset);offset+=len(line)
  for r in d['commands']:
   if lines[r['line']-1].decode('ascii').strip()!=r['text'] or offsets[r['line']-1]!=r['rom_offset']:raise ValueError('audio event source line differs')


def report(d):
 s=d['summary'];return f'''# 原剧情脚本的音乐与音效引用

原 ASCII 主脚本共观察 {s['script_commands']} 条音频相关指令：116 音乐选择 395 条，117 效果选择 317 条，118 开关状态 2 条，176 保存当前音乐编号 36 条，177 恢复保存编号 34 条。保留行号、ROM 位置、标签与词法条件。

原 VM 0x0800C64C 分发与原音频封装实际执行 {s['native_cases']} 组不同参数；实际执行原 manager getter、2122C 查询和 21370 状态写入。118 将参数写入 manager+8；176 把 manager+4 编号存入 VM+50C，177 从该处读取再调用音乐选择。夹具的恢复编号为 20，不能给全部恢复指令硬关联同一曲目。

另执行 {s['continuous_recipes']} 组连续夹具、{s['continuous_steps']} 步：选择/保存/切换/恢复音乐，保存/恢复特殊控制编号 34，以及关闭效果后跳过请求、重新启用再开始/停止效果。跨步保存 manager 与 VM 字节，全部按实际原写入与调用逐项核对；这些受控序列不等于完整剧情运行。

- 字面选择关联 {s['linked_headers']} 个不同原头部。音乐 34 的 {s['music_control_requests']} 次请求、效果 87 的 {s['effect_control_requests']} 次请求为原特殊控制，未伪造曲目头部。
- {s['commands_with_map_candidates']} 条指令找到地图上下文候选，合计 {s['context_candidates']} 个见证，覆盖 {s['base_map_selectors']} 个基础地图编号。27 条没有已知地图上下文，继续保留。
- 保存完整原脚本与逐例 manager 48/VM 2048 字节前后状态；轨迹记录原写入位置、值与 PC。

## 范围

字符串构造和下游音频开始/停止/参数函数隔离；本批验证 VM 参数转发与状态，未渲染声音。地图见证来自静态有界控制流与回调注册候选，不证明条件成立、真实剧情顺序或实际播放场景；词法条件未擅自求值。此处不先命名曲目。Demo 未更改。

机器数据：[audio-events.json](audio-events.json)。查看页可按编号、脚本标签、条件或地图候选检索原引用。
'''


def preview(src,d):
 target=src/'audio-events';payload=json.dumps(d,ensure_ascii=False).replace('<','\\u003c')
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原剧情音频引用</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}select{max-width:100%;width:850px}pre{white-space:pre-wrap}</style><h1>原剧情音乐与音效引用</h1><p><a href="../index.html">返回素材库</a> · 地图上下文为静态候选，未渲染声音。</p><input id="query" placeholder="header、原指令、标签、地图候选"><p id="count"></p><select id="command"></select><pre id="evidence"></pre><script id="data" type="application/json">'''+payload+'''</script><script>const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);let rows=[];function show(){$('evidence').textContent=JSON.stringify(rows[$('command').selectedIndex]||null,null,2)}function filter(){const q=$('query').value.trim().toLowerCase();rows=data.commands.filter(r=>JSON.stringify(r).toLowerCase().includes(q));$('command').replaceChildren();for(const r of rows){const o=document.createElement('option');o.textContent='line '+r.line+' · '+r.text+' · '+r.link.kind+' · '+(r.link.header_id||'state/control');$('command').append(o)}$('count').textContent=rows.length+' / '+data.commands.length;show()}$('query').addEventListener('input',filter);$('command').onchange=show;filter();</script></html>'''
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');a=parser.parse_args()
 if a.check and a.rom:parser.error('--check cannot execute ROM')
 if not a.check and not(a.rom and a.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-events.json';d=read(path) if a.check else build(root,a.rom.read_bytes(),a.src);validate(root,d,a.src);text=report(d)
 if a.check:
  if path.with_name('AUDIO-EVENTS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale audio event report')
 else:
  path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-EVENTS.md').write_text(text,encoding='utf-8');preview(a.src,d)
 print('AUDIO_EVENTS: PASSED '+json.dumps(d['summary'],sort_keys=True))


if __name__=='__main__':main()
