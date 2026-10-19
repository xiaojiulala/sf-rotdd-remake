#!/usr/bin/env python3
"""Preserve initialized RAM voice descriptors missed by MIDI program selection."""
import argparse,json,struct
from pathlib import Path
try:
 from .trace_audio_sequences import trace_native,STATE_BYTES,read,digest,sha
except ImportError:
 from trace_audio_sequences import trace_native,STATE_BYTES,read,digest,sha

SELECTED=('audio.header.0015BF4C','audio.header.0016D0F0')
DEFAULT='010000000000000000000000'


def contract():return dict(selected_headers=list(SELECTED),main_calls_per_header=64,original_initialization_store=0x80720CC,initialized_descriptor_hex=DEFAULT,
 regions=[dict(address=a,bytes=n) for a,n in ((0x2200000,64),(0x2210000,1280),(0x2220000,1024))],
 old_channel_chains_zero=True,channel_allocation_bypassed=True,full_engine_initialization_verified=False,audio_rendered=False,default_voice_audibility_verified=False,full_midi_conversion_verified=False,demo_changed=False)


def summarize(d):return dict(headers=len(d['headers']),main_calls=sum(len(r['steps']) for r in d['headers']),command_dispatches=sum(len(r['commands']) for r in d['headers']),note_prefixes=sum(len(r['note_prefixes']) for r in d['headers']),initialized_ram_notes=sum(n['resolved_rom_source_pointer'] is None for r in d['headers'] for n in r['note_prefixes']))


def build(root,rom,src):
 audio=read(root/'art/library/audio-index.json')
 if sha(rom)!=audio['rom_sha256']:raise ValueError('wrong ROM')
 audio['tables']['headers']=[h for h in audio['tables']['headers'] if h['id'] in SELECTED];rows,states=trace_native(rom,audio,main_calls=64)
 target=src/'audio-defaults';target.mkdir(parents=True,exist_ok=True);(target/'state-before-after.bin').write_bytes(states)
 d=dict(schema_version=1,rom_sha256=sha(rom),audio_index_sha256=digest(root/'art/library/audio-index.json'),audio_sequences_sha256=digest(root/'art/library/audio-sequences.json'),contract=contract(),headers=rows,
 snapshots=dict(file='audio-defaults/state-before-after.bin',bytes=len(states),record_stride=STATE_BYTES*2,sha256=sha(states)),
 code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x720AA,0x720D0),(0x72A20,0x72A34))]);d['summary']=summarize(d);return d


def validate(root,d,src=None):
 audio=read(root/'art/library/audio-index.json');by_id={h['id']:h for h in audio['tables']['headers']}
 if d['schema_version']!=1 or d['rom_sha256']!=audio['rom_sha256'] or d['audio_index_sha256']!=digest(root/'art/library/audio-index.json') or d['audio_sequences_sha256']!=digest(root/'art/library/audio-sequences.json') or d['contract']!=contract():raise ValueError('wrong initialized audio scope/source')
 if [r['header_id'] for r in d['headers']]!=list(SELECTED):raise ValueError('wrong selected default cases')
 offset=0;observations=[]
 for r in d['headers']:
  h=by_id[r['header_id']]
  if len(r['steps'])!=64 or r['mmio_writes']:raise ValueError('wrong default call scope')
  for i,s in enumerate(r['steps']):
   if s['call']!=i or s['snapshot_offset']!=offset or len(s['track_cursors'])!=h['count_byte']:raise ValueError('wrong default state layout')
   if i and s['before_sha256']!=r['steps'][i-1]['after_sha256']:raise ValueError('wrong default state continuity')
   offset+=STATE_BYTES*2
  for c in r['commands']:
   if c['effective_opcode']!=(c['raw_byte'] if c['raw_byte']>=128 else c['prior_running_status']) or c['cursor_at_dispatch']!=c['source_pointer']+int(c['raw_byte']>=128):raise ValueError('wrong default command fetch')
  for n in r['note_prefixes']:
   c=r['commands'][n['dispatch_index']];raw=bytes.fromhex(n['prefix_hex'])
   if c['track']!=n['track'] or c['main_call']!=n['main_call'] or n['length_index']!=c['effective_opcode']-0xCF or n['cursor_after_prefix']!=c['source_pointer']+len(raw) or not raw or raw[0]!=c['raw_byte'] or n['resolution_rejected']:raise ValueError('wrong default note prefix')
   if n['resolved_rom_source_pointer'] is None:
    if n['resolved_descriptor_hex']!=DEFAULT or n['resolved_descriptor_pointer']!=n['track_pointer']+0x24 or n['resolved_source_equals_rom'] is not None or any(v['track']==n['track'] and v['dispatch_index']<=n['dispatch_index'] for v in r['instrument_descriptors']):raise ValueError('wrong initialized RAM voice provenance')
    observations.append((r['header_id'],n['track'],n['native_sequence_step'],n['pitch'],n['velocity']))
   elif not n['resolved_source_equals_rom']:raise ValueError('wrong observed ROM voice')
 if observations!=[(SELECTED[0],8,15,87,60),(SELECTED[1],7,14,71,100)]:raise ValueError('missing initialized default notes')
 if d['summary']!=summarize(d) or d['snapshots']['bytes']!=offset or d['snapshots']['record_stride']!=STATE_BYTES*2:raise ValueError('wrong default summary/archive')
 if src:
  raw=(src/d['snapshots']['file']).read_bytes()
  if len(raw)!=offset or sha(raw)!=d['snapshots']['sha256']:raise ValueError('wrong default state archive')
  for r in d['headers']:
   for s in r['steps']:
    o=s['snapshot_offset'];a=raw[o:o+STATE_BYTES];b=raw[o+STATE_BYTES:o+STATE_BYTES*2]
    if sha(a)!=s['before_sha256'] or sha(b)!=s['after_sha256'] or struct.unpack_from('<I',b,12)[0]!=s['native_step_counter']:raise ValueError('wrong default complete state')
   first=r['steps'][0]['snapshot_offset'];a=raw[first:first+STATE_BYTES];b=raw[first+STATE_BYTES:first+STATE_BYTES*2]
   for n in r['note_prefixes']:
    if n['resolved_rom_source_pointer'] is None:
     at=64+n['track']*80+0x24
     if a[at:at+12]!=bytes(12) or b[at:at+12].hex()!=DEFAULT:raise ValueError('default descriptor was not initialized by original main call')


def report(d):
 s=d['summary'];return f'''# 原驱动初始化默认音色

外部 MIDI 中发现两处音符出现前没有 program change：0015BF4C 的轨道 8、内部步 15、键 87、力度 60；0016D0F0 的轨道 7、内部步 14、键 71、力度 100。

对这两个原头部分别从零夹具执行原头部准备，再调用原 72014 主入口 64 次。共 {s['main_calls']} 次调用、{s['command_dispatches']} 次分发、{s['note_prefixes']} 个音符前缀；次数不是视频帧或时长。

这两处原音符的描述位于 RAM 的 track+24，为 `{DEFAULT}`，不是 bank program 0。原主入口 720CC 初始化首字节为 1；完整状态验证首次主入口前描述全零、之后成为该值，且音符前没有该轨道的 VOICE 复制。它们没有 ROM 描述源，不能为了所有来源都是 ROM 而强行关联 bank。

MIDI 接收端默认 program 与这个原驱动初始化描述没有自动等价关系。已生成 MIDI 保持研究用途，不能声称所有乐器映射完整；本批没有修改转换工具，也没有伪造 program 映射。

保存三块完整前后状态 {d['snapshots']['bytes']} 字节与逐次原操作数。原音色重定向仍在 7238C 隔离通道分配，未渲染声音，也未验证默认描述实际发声或听感。Demo 未更改。

机器数据：[audio-defaults.json](audio-defaults.json)。
'''


def preview(src,d):
 target=src/'audio-defaults';payload=json.dumps(d,ensure_ascii=False).replace('<','\\u003c')
 page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原初始化默认音色</title><style>body{font:15px sans-serif;margin:24px}pre{white-space:pre-wrap}</style><h1>原初始化默认音色</h1><p><a href="../index.html">返回素材库</a> · 两个有界用例，未渲染声音。</p><pre id="evidence"></pre><script id="data" type="application/json">'+payload+'</script><script>const data=JSON.parse(document.getElementById("data").textContent);document.getElementById("evidence").textContent=JSON.stringify(data.headers.map(r=>({header_id:r.header_id,initialized_ram_notes:r.note_prefixes.filter(n=>n.resolved_rom_source_pointer===null)})),null,2);</script></html>'
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');a=parser.parse_args()
 if a.check and a.rom:parser.error('--check cannot execute ROM')
 if not a.check and not(a.rom and a.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-defaults.json';d=read(path) if a.check else build(root,a.rom.read_bytes(),a.src);validate(root,d,a.src);text=report(d)
 if a.check:
  if path.with_name('AUDIO-DEFAULTS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale initialized audio report')
 else:
  path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-DEFAULTS.md').write_text(text,encoding='utf-8');preview(a.src,d)
 print('AUDIO_DEFAULTS: PASSED '+json.dumps(d['summary'],sort_keys=True))


if __name__=='__main__':main()
