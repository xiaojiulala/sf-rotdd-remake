#!/usr/bin/env python3
"""Preserve bounded original sequence reads and instrument descriptor resolution."""
import argparse,json,struct
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R5,UC_ARM_REG_R9
try:
 from .catalog_people_ui import read,digest
 from .catalog_map_attributes import sha
 from .investigate_original_gaps import LoaderProbe
except ImportError:
 from catalog_people_ui import read,digest
 from catalog_map_attributes import sha
 from investigate_original_gaps import LoaderProbe

REGIONS=((0x2200000,64),(0x2210000,1280),(0x2220000,1024))
STATE_BYTES=sum(n for _,n in REGIONS)

def trace_native(rom,audio,main_calls=8):
 p=LoaderProbe(rom);player=0x2200000;tracks=0x2210000;sound=0x2220000;commands=0x30017B0;magic=0x68736D53;events=[];notes=[];mmio=[];pending=[None];fetch=[None];voice_pending=[None];resolve_pending=[None];voice_sources=[{}];voices=[];results=[];tick=[0];states=bytearray()
 
 def capture():return b''.join(bytes(p.cpu.mem_read(a,n)) for a,n in REGIONS)
 def hook(cpu,address,size,unused):
  if address==0x80720D0:
   track=cpu.reg_read(UC_ARM_REG_R5);pointer=int.from_bytes(cpu.mem_read(track+0x40,4),'little');fetch[0]=dict(source_pointer=pointer,raw_byte=cpu.mem_read(pointer,1)[0],prior_running_status=cpu.mem_read(track+7,1)[0],track=(track-tracks)//80)
  elif address==0x80720E6:
   track=cpu.reg_read(UC_ARM_REG_R5);pointer=int.from_bytes(cpu.mem_read(track+0x40,4),'little');f=fetch[0];assert f is not None and f['track']==(track-tracks)//80;opcode=cpu.reg_read(p.regs[1]);assert opcode==(f['raw_byte'] if f['raw_byte']>=0x80 else f['prior_running_status']);assert pointer==f['source_pointer']+int(f['raw_byte']>=0x80);events.append(dict(main_call=tick[0],**f,effective_opcode=opcode,cursor_at_dispatch=pointer));fetch[0]=None
  elif address==0x8071F44:
   track=cpu.reg_read(p.regs[1]);cursor=int.from_bytes(cpu.mem_read(track+0x40,4),'little');index=cpu.mem_read(cursor,1)[0];bank=int.from_bytes(cpu.mem_read(cpu.reg_read(p.regs[0])+0x30,4),'little');source=bank+index*12;voice_pending[0]=dict(main_call=tick[0],dispatch_index=len(events)-1,track_pointer=track,track=(track-tracks)//80,selector=index,source_pointer=source,raw_hex=bytes(cpu.mem_read(source,12)).hex())
  elif address==0x8071F70:
   v=voice_pending[0];assert v is not None and bytes(cpu.mem_read(v['track_pointer']+0x24,12)).hex()==v['raw_hex'];voices.append(v);voice_sources[0][v['track']]=v['source_pointer'];voice_pending[0]=None
  elif address==0x80722F0:pending[0]=dict(main_call=tick[0],dispatch_index=len(events)-1,length_index=cpu.reg_read(p.regs[0]),player=cpu.reg_read(p.regs[1]),track_pointer=cpu.reg_read(p.regs[2]))
  elif address==0x807236E:
   r=resolve_pending[0];assert r is not None;r['resolution_rejected']=True;resolve_pending[0]=None
  elif address==0x807238C:
   r=resolve_pending[0];assert r is not None;track=r['track_pointer'];descriptor=bytes(cpu.mem_read(track+0x24,12));expected_pointer=track+0x24;expected_pitch=r['pitch']
   if descriptor[0]&0xC0:
    index=cpu.mem_read(int.from_bytes(descriptor[8:12],'little')+r['pitch'],1)[0] if descriptor[0]&0x40 else r['pitch'];expected_pointer=int.from_bytes(descriptor[4:8],'little')+index*12
    child=bytes(cpu.mem_read(expected_pointer,12));assert not child[0]&0xC0
    if descriptor[0]&0x80:expected_pitch=child[1]
   actual_pointer=cpu.reg_read(UC_ARM_REG_R9);assert actual_pointer==expected_pointer and cpu.reg_read(p.regs[3])==expected_pitch
   raw=bytes(cpu.mem_read(actual_pointer,12));source=actual_pointer if 0x8000000<=actual_pointer<0x9000000 else voice_sources[0].get(r['track']);r.update(resolved_rom_source_pointer=source,resolved_source_equals_rom=(raw==rom[source-0x8000000:source-0x8000000+12]) if source is not None else None,resolution_rejected=False,resolved_descriptor_pointer=actual_pointer,resolved_descriptor_hex=raw.hex(),resolved_pitch=expected_pitch,native_stack_adjustment=int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp)+0x14,4),'little',signed=True));resolve_pending[0]=None;cpu.reg_write(p.pc,0x80724D7)
  else:
   track=cpu.reg_read(UC_ARM_REG_R5);r=pending[0];assert r is not None and r['track_pointer']==track;r.update(prefix_hex=rom[events[-1]['source_pointer']-0x8000000:int.from_bytes(cpu.mem_read(track+0x40,4),'little')-0x8000000].hex(),native_sequence_step=int.from_bytes(cpu.mem_read(player+0xC,4),'little'),key_shift=int.from_bytes(cpu.mem_read(track+0xA,1),'little',signed=True),track=(track-tracks)//80,parsed_length=cpu.mem_read(track+4,1)[0],pitch=cpu.mem_read(track+5,1)[0],velocity=cpu.mem_read(track+6,1)[0],cursor_after_prefix=int.from_bytes(cpu.mem_read(track+0x40,4),'little'));notes.append(r);pending[0]=None;resolve_pending[0]=r
 def store(cpu,access,address,size,value,unused):
  if 0x4000000<=address<0x4001000:mmio.append([address,size,value,cpu.reg_read(p.pc)])
 for address in (0x80720D0,0x80720E6,0x8071F44,0x8071F70,0x80722F0,0x8072336,0x807236E,0x807238C):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
 p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)
 p.call(0x8071E50,[commands]);assert bytes(p.cpu.mem_read(commands,36*4))==rom[0x7B0A8:0x7B0A8+36*4]
 for h in audio['tables']['headers']:
  state=bytearray(64);state[8]=16;struct.pack_into('<I',state,0x2C,tracks);struct.pack_into('<I',state,0x34,magic);global_state=bytearray(0x400);struct.pack_into('<I',global_state,0,magic);struct.pack_into('<I',global_state,0x34,commands);struct.pack_into('<I',global_state,0x38,0x80722F1);p.cpu.mem_write(player,bytes(state));p.cpu.mem_write(tracks,bytes(16*80));p.cpu.mem_write(sound,bytes(global_state));p.cpu.mem_write(0x3007FF0,struct.pack('<I',sound));events.clear();notes.clear();voices.clear();voice_sources[0].clear();mmio.clear();p.call(0x8072E14,[player,0x8000000+h['rom_offset']]);steps=[]
  for t in range(main_calls):
   tick[0]=t;before=capture();p.call(0x8072014,[player]);after=capture();state_offset=len(states);states.extend(before+after);steps.append(dict(call=t,snapshot_offset=state_offset,before_sha256=sha(before),after_sha256=sha(after),player_status=int.from_bytes(p.cpu.mem_read(player+4,4),'little'),native_step_counter=int.from_bytes(p.cpu.mem_read(player+0xC,4),'little'),track_cursors=[p.words(tracks+i*80+0x40,1)[0] for i in range(h['count_byte'])]))
  assert pending[0] is None and fetch[0] is None and voice_pending[0] is None and resolve_pending[0] is None
  results.append(dict(header_id=h['id'],steps=steps,commands=list(events),note_prefixes=list(notes),instrument_descriptors=list(voices),mmio_writes=list(mmio)))
  if len(results)%20==0:print(f'AUDIO_SEQUENCES: {len(results)} headers traced',flush=True)
 return results,bytes(states)


def contract():
 return dict(native_main=0x8072014,native_header=0x8072E14,native_command_init=0x8071E50,command_table_source=0x7B0A8,command_count=36,
  command_table_ram=0x30017B0,main_calls_per_header=8,regions=[dict(address=a,bytes=n) for a,n in REGIONS],
  original_key_shift_offset=0xA,note_resolution_boundary=0x807238C,forced_epilogue=0x80724D7,
  old_channel_chains_zero=True,player_callbacks_zero=True,channel_allocation_bypassed=True,
  complete_engine_initialization_verified=False,full_sequence_coverage_verified=False,audio_rendered=False,main_calls_are_video_frames=False,demo_changed=False)


def summary(data):
 rows=data['headers']
 return dict(headers=len(rows),main_calls=sum(len(r['steps']) for r in rows),command_dispatches=sum(len(r['commands']) for r in rows),
  running_status_dispatches=sum(c['raw_byte']<0x80 for r in rows for c in r['commands']),note_prefixes=sum(len(r['note_prefixes']) for r in rows),
  descriptor_copies=sum(len(r['instrument_descriptors']) for r in rows),unique_descriptor_sources=len(data['descriptors']),
  rejected_resolutions=sum(n['resolution_rejected'] for r in rows for n in r['note_prefixes']),mmio_writes=sum(len(r['mmio_writes']) for r in rows))


def build(root,rom,src):
 audio=read(root/'art/library/audio-index.json')
 if sha(rom)!=audio['rom_sha256']:raise ValueError('wrong ROM')
 rows,states=trace_native(rom,audio);sources={}
 for r in rows:
  for v in r['instrument_descriptors']:sources[v['source_pointer']]=v['raw_hex']
  for n in r['note_prefixes']:
   if n['resolved_rom_source_pointer'] is None or not n['resolved_source_equals_rom']:raise ValueError('missing original descriptor source')
   sources[n['resolved_rom_source_pointer']]=n['resolved_descriptor_hex']
 target=src/'audio-sequences';target.mkdir(parents=True,exist_ok=True)
 table=rom[0x7B0A8:0x7B138];(target/'command-table.bin').write_bytes(table);(target/'state-before-after.bin').write_bytes(states)
 descriptors=[]
 for ptr,raw in sorted(sources.items()):
  b=bytes.fromhex(raw)
  if b!=rom[ptr-0x8000000:ptr-0x8000000+12]:raise ValueError('descriptor ROM mismatch')
  name=f'audio-sequences/descriptors/{ptr-0x8000000:08X}.bin';path=src/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b)
  descriptors.append(dict(source_pointer=ptr,raw_hex=raw,sha256=sha(b),file=name))
 data=dict(schema_version=1,rom_sha256=sha(rom),audio_index_sha256=digest(root/'art/library/audio-index.json'),contract=contract(),headers=rows,descriptors=descriptors,
  command_table=dict(file='audio-sequences/command-table.bin',raw_hex=table.hex(),sha256=sha(table)),
  snapshots=dict(file='audio-sequences/state-before-after.bin',record_stride=STATE_BYTES*2,bytes=len(states),sha256=sha(states)),
  code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x71DE8,0x724D8),(0x72E14,0x72EF4))]);data['summary']=summary(data);return data


def validate(root,data,src=None):
 audio=read(root/'art/library/audio-index.json')
 if data['schema_version']!=1 or data['rom_sha256']!=audio['rom_sha256'] or data['audio_index_sha256']!=digest(root/'art/library/audio-index.json') or data['contract']!=contract():raise ValueError('wrong sequence scope/source')
 if [r['header_id'] for r in data['headers']]!=[h['id'] for h in audio['tables']['headers']]:raise ValueError('incomplete sequence header coverage')
 descriptors={d['source_pointer']:d for d in data['descriptors']};used=set();offset=0
 if len(descriptors)!=len(data['descriptors']):raise ValueError('duplicate descriptor source')
 for ptr,d in descriptors.items():
  raw=bytes.fromhex(d['raw_hex'])
  if len(raw)!=12 or d['sha256']!=sha(raw) or d['file']!=f'audio-sequences/descriptors/{ptr-0x8000000:08X}.bin':raise ValueError('wrong descriptor bytes/path')
 for r,h in zip(data['headers'],audio['tables']['headers']):
  if len(r['steps'])!=8 or r['mmio_writes']:raise ValueError('wrong bounded sequence calls/MMIO')
  for i,s in enumerate(r['steps']):
   if s['call']!=i or s['snapshot_offset']!=offset or len(s['track_cursors'])!=h['count_byte']:raise ValueError('wrong sequence snapshot layout')
   if i and s['before_sha256']!=r['steps'][i-1]['after_sha256']:raise ValueError('broken complete state continuity')
   offset+=STATE_BYTES*2
  for c in r['commands']:
   expected=c['raw_byte'] if c['raw_byte']>=0x80 else c['prior_running_status']
   if c['effective_opcode']!=expected or c['cursor_at_dispatch']!=c['source_pointer']+int(c['raw_byte']>=0x80) or not 0<=c['track']<h['count_byte'] or not 0<=c['main_call']<8:raise ValueError('wrong native command fetch/running status')
  for v in r['instrument_descriptors']:
   c=r['commands'][v['dispatch_index']];source=h['bank_pointer_candidate']+v['selector']*12;d=descriptors.get(source);used.add(source)
   if c['effective_opcode']!=0xBD or c['track']!=v['track'] or c['main_call']!=v['main_call'] or v['source_pointer']!=source or d is None or v['raw_hex']!=d['raw_hex']:raise ValueError('wrong original descriptor copy')
  for n in r['note_prefixes']:
   c=r['commands'][n['dispatch_index']];source=n['resolved_rom_source_pointer'];d=descriptors.get(source);used.add(source);raw=bytes.fromhex(n['prefix_hex'])
   if c['effective_opcode']<0xCF or n['length_index']!=c['effective_opcode']-0xCF or c['track']!=n['track'] or c['main_call']!=n['main_call']:raise ValueError('wrong note command association')
   if not raw or raw[0]!=c['raw_byte'] or n['cursor_after_prefix']!=c['source_pointer']+len(raw):raise ValueError('wrong original note prefix bytes')
   if n['resolution_rejected'] or not n['resolved_source_equals_rom'] or d is None or d['raw_hex']!=n['resolved_descriptor_hex']:raise ValueError('wrong resolved ROM descriptor')
   if n['track_pointer']!=REGIONS[1][0]+n['track']*80 or n['player']!=REGIONS[0][0] or not 0<=n['native_sequence_step']<r['steps'][-1]['native_step_counter'] or not -128<=n['key_shift']<=127:raise ValueError('wrong note state fields')
 if used!=set(descriptors) or data['summary']!=summary(data) or data['snapshots']['bytes']!=offset or data['snapshots']['record_stride']!=STATE_BYTES*2:raise ValueError('wrong sequence source coverage/summary')
 table=data['command_table'];raw=bytes.fromhex(table['raw_hex'])
 if len(raw)!=144 or table['sha256']!=sha(raw) or table['file']!='audio-sequences/command-table.bin':raise ValueError('wrong original command table')
 if src:
  for entry in [data['snapshots'],table,*data['descriptors']]:
   path=src/entry['file']
   if sha(path.read_bytes())!=entry['sha256']:raise ValueError('sequence archive hash mismatch')
  states=(src/data['snapshots']['file']).read_bytes()
  if len(states)!=offset:raise ValueError('sequence archive size mismatch')
  for r in data['headers']:
   for s in r['steps']:
    o=s['snapshot_offset'];a=states[o:o+STATE_BYTES];b=states[o+STATE_BYTES:o+STATE_BYTES*2]
    if sha(a)!=s['before_sha256'] or sha(b)!=s['after_sha256'] or struct.unpack_from('<I',b,0xC)[0]!=s['native_step_counter']:raise ValueError('sequence snapshot content mismatch')


def report(data):
 s=data['summary'];return f'''# 原音频序列前段与音色描述来源

对 {s['headers']} 个原头部分别调用原主入口 0x08072014 八次，共 {s['main_calls']} 次。调用次数不等于视频帧数或播放时长，内部步数单独记录。

- {s['command_dispatches']} 次原命令分发，其中 {s['running_status_dispatches']} 次使用此前状态；记录原字节、源指针与原游标。
- 原 71E50 将 ROM 7B0A8 的 36 个指针复制到 RAM 命令表，并逐字节比较。
- {s['note_prefixes']} 个原音符前缀，保留长度、键值、力度、有符号 track+0A 字段、内部步数、原操作数字节与分发关联。
- {s['descriptor_copies']} 次原音色描述复制与音符重定向合计关联 {s['unique_descriptor_sources']} 个不同 12 字节 ROM 描述，逐字节核对并单独存档。
- 每次主入口调用保存 player、16 个轨道槽、声音状态三块完整前后字节。捕获范围不是完整原结构大小断言。

## 验证范围

全局 +34/+38 提供原命令表和音符入口，player+38/+3C 回调及旧通道链设为零；不是完整原驱动初始化。原音色重定向实际执行，抵达 7238C 后跳到原 epilogue 724D7，跳过真正通道分配。本批未产生 MMIO 写入，也未渲染声音，不能据此声称完整歌曲、音色或原声还原。

`audio-sequences/` 保存原命令表、描述源与 {data['snapshots']['bytes']} 字节状态；JSON 保存逐次原读取和 SHA256。状态每例前后步长 {STATE_BYTES*2}，区域顺序 player 64、轨道 1280、声音状态 1024。查看页供查证，不播放伪造音频。Demo 未更改。

机器索引：[audio-sequences.json](audio-sequences.json)。
'''


def preview(src,data):
 target=src/'audio-sequences';payload=json.dumps(data,ensure_ascii=False).replace('<','\\u003c')
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原音频序列前段</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}select{max-width:100%;width:600px}pre{white-space:pre-wrap}</style><h1>原音频序列前段与音色来源</h1><p><a href="../index.html">返回素材库</a> · 八次受控主入口调用；跳过通道分配，未渲染声音。</p><input id="query" placeholder="header 编号"><p id="count"></p><select id="header"></select><pre id="evidence"></pre><script id="data" type="application/json">'''+payload+'''</script><script>const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);let rows=[];function show(){$('evidence').textContent=JSON.stringify(rows[$('header').selectedIndex]||null,null,2)}function filter(){const q=$('query').value.trim().toLowerCase();rows=data.headers.filter(r=>r.header_id.toLowerCase().includes(q));$('header').replaceChildren();for(const r of rows){const o=document.createElement('option');o.textContent=r.header_id+' · '+r.commands.length+' commands · '+r.note_prefixes.length+' notes';$('header').append(o)}$('count').textContent=rows.length+' / '+data.headers.length;show()}$('query').addEventListener('input',filter);$('header').onchange=show;filter();</script></html>'''
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
 if args.check and args.rom:parser.error('--check cannot execute ROM')
 if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-sequences.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data,args.src);text=report(data)
 if args.check:
  if path.with_name('AUDIO-SEQUENCES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale sequence report')
 else:
  path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-SEQUENCES.md').write_text(text,encoding='utf-8');preview(args.src,data)
 print('AUDIO_SEQUENCES: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
