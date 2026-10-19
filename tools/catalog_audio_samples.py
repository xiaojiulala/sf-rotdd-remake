#!/usr/bin/env python3
"""Catalog bounded bank candidates and original sample bytes with native redirect checks."""
import argparse,json,struct
from collections import Counter
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R9
try:
 from .catalog_people_ui import read,digest
 from .catalog_map_attributes import sha
 from .investigate_original_gaps import LoaderProbe
except ImportError:
 from catalog_people_ui import read,digest
 from catalog_map_attributes import sha
 from investigate_original_gaps import LoaderProbe

def native_grid(rom,banks):
 p=LoaderProbe(rom);player=0x2200000;track=0x2210000;args=0x2240000;result=[None];rows=[];snapshots=bytearray()
 def hook(cpu,address,size,unused):
  if address==0x807236E:result[0]=dict(rejected=True)
  else:
   ptr=cpu.reg_read(UC_ARM_REG_R9);result[0]=dict(rejected=False,resolved_pointer=ptr,resolved_hex=bytes(cpu.mem_read(ptr,12)).hex(),resolved_pitch=cpu.reg_read(p.regs[3]))
  cpu.reg_write(p.pc,0x80724D7)
 for a in (0x807236E,0x807238C):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=a,end=a)
 for bank in banks:
  for i in range(128):
   raw=rom[bank+i*12:bank+(i+1)*12]
   if raw[0] not in (0x40,0x80):continue
   for pitch in range(128):
    state=bytearray(80);state[0x24:0x30]=raw;struct.pack_into('<I',state,0x40,args);p.cpu.mem_write(track,bytes(state));p.cpu.mem_write(player,bytes(64));p.cpu.mem_write(args,bytes([pitch,100,0x80]));result[0]=None;before=bytes(p.cpu.mem_read(player,64))+bytes(p.cpu.mem_read(track,80));p.call(0x80722F0,[1,player,track]);assert result[0] is not None
    index=rom[struct.unpack_from('<I',raw,8)[0]-0x8000000+pitch] if raw[0]==0x40 else pitch;child=struct.unpack_from('<I',raw,4)[0]+index*12;childraw=rom[child-0x8000000:child-0x8000000+12];rejected=bool(childraw[0]&0xC0)
    assert result[0]['rejected']==rejected
    if not rejected:assert result[0]['resolved_pointer']==child and result[0]['resolved_hex']==childraw.hex() and result[0]['resolved_pitch']==(childraw[1] if raw[0]&0x80 else pitch)
    after=bytes(p.cpu.mem_read(player,64))+bytes(p.cpu.mem_read(track,80));offset=len(snapshots);snapshots.extend(before+after);rows.append(dict(snapshot_offset=offset,before_sha256=sha(before),after_sha256=sha(after),bank=bank,selector=i,pitch=pitch,index=index,child_pointer=child,child_hex=childraw.hex(),**result[0]))
 return rows,bytes(snapshots)


def scope():return dict(program_candidates_per_bank=128,physical_bank_lengths_verified=False,keymap_read_window=128,physical_keymap_lengths_verified=False,
 original_redirect_grid=True,original_note_entry=0x80722F0,boundary=0x807238C,reject_boundary=0x807236E,forced_epilogue=0x80724D7,
 input_length_index=1,input_velocity=100,input_terminator=128,player=0x2200000,track=0x2210000,arguments=0x2240000,
 old_channel_chains_zero=True,channel_allocation_bypassed=True,full_engine_initialization_verified=False,audio_rendered=False,sample_playback_verified=False,demo_changed=False)


def classify(raw,headers):
 typ=raw[0];ptr=struct.unpack_from('<I',raw,4)[0]
 if typ in (0,8):
  h=headers.get(ptr)
  if h:
   flags,pitch,loop,length=struct.unpack('<IIII',bytes.fromhex(h))
   if flags in (0,0x40000000) and 16<=length<=0x3FFFFF and pitch and 0<=ptr-0x8000000<=17940992-16-length:return 'pcm_s8',ptr,16+length
  return 'unresolved_sample_header',ptr,None
 if typ in (3,11):return ('wave_4bit',ptr,16) if 0<=ptr-0x8000000<=17940992-16 else ('unresolved_wave_pointer',ptr,None)
 if typ in (1,2,9,10):return 'hardware_pulse',None,None
 if typ in (4,12):return 'hardware_noise',None,None
 if typ in (64,128):return 'redirect',None,None
 return 'unresolved_type',None,None


def summarize(d):return dict(bank_candidates=len(d['banks']),program_candidates=len(d['banks'])*128,candidate_descriptor_windows=len(d['descriptors']),native_redirect_cases=len(d['grid']),
 rejected_redirects=sum(r['rejected'] for r in d['grid']),sample_sources=len(d['samples']),sample_kinds=dict(sorted(Counter(s['kind'] for s in d['samples']).items())),original_sample_bytes=sum(s['bytes'] for s in d['samples']),
 unresolved_candidates=sum(r['kind'].startswith('unresolved') for r in d['descriptors']))


def build(root,rom,src):
 audio=read(root/'art/library/audio-index.json');prefix=read(root/'art/library/audio-sequences.json')
 if sha(rom)!=audio['rom_sha256']:raise ValueError('wrong ROM')
 banks=sorted({h['bank_pointer_candidate']-0x8000000 for h in audio['tables']['headers'] if h['count_byte']});grid,states=native_grid(rom,banks);target=src/'audio-samples';target.mkdir(parents=True,exist_ok=True)
 entries=[];maps={};descriptors={};header_candidates={}
 for bank in banks:
  raw=rom[bank:bank+1536];file=f'audio-samples/banks/{bank:08X}.bin';entries.append(dict(rom_offset=bank,raw_hex=raw.hex(),file=file,sha256=sha(raw)))
  for i in range(128):
   ptr=0x8000000+bank+i*12;r=raw[i*12:i*12+12];descriptors[ptr]=r
   if r[0]==64:
    m=struct.unpack_from('<I',r,8)[0];b=rom[m-0x8000000:m-0x8000000+128];maps[m]=dict(pointer=m,raw_hex=b.hex(),file=f'audio-samples/keymaps/{m-0x8000000:08X}.bin',sha256=sha(b))
 for row in grid:descriptors[row['child_pointer']]=bytes.fromhex(row['child_hex'])
 for raw in descriptors.values():
  if raw[0] in (0,8):
   ptr=struct.unpack_from('<I',raw,4)[0];off=ptr-0x8000000
   if 0<=off<=len(rom)-16:header_candidates[ptr]=rom[off:off+16].hex()
 samples={};candidate_rows=[]
 for ptr,raw in sorted(descriptors.items()):
  kind,sample,n=classify(raw,header_candidates);candidate_rows.append(dict(pointer=ptr,raw_hex=raw.hex(),kind=kind,sample_pointer=sample))
  if n is not None:
   off=sample-0x8000000
   if not 0<=off<=len(rom)-n:raise ValueError('sample out of ROM')
   b=rom[off:off+n]
   if sample not in samples:samples[sample]=dict(id=f'audio.sample.{off:08X}',pointer=sample,kind=kind,bytes=n,file=f'audio-samples/raw/{off:08X}.bin',sha256=sha(b),header_hex=b[:16].hex(),descriptor_references=[])
   samples[sample]['descriptor_references'].append(ptr)
 for old in prefix['descriptors']:
  if old['source_pointer'] not in descriptors or descriptors[old['source_pointer']].hex()!=old['raw_hex']:raise ValueError('lost observed original descriptor')
 data=dict(schema_version=1,rom_sha256=sha(rom),audio_index_sha256=digest(root/'art/library/audio-index.json'),audio_sequences_sha256=digest(root/'art/library/audio-sequences.json'),contract=scope(),banks=entries,keymaps=list(maps.values()),descriptors=candidate_rows,sample_header_candidates=[dict(pointer=k,raw_hex=v) for k,v in sorted(header_candidates.items())],samples=list(samples.values()),grid=grid,
  snapshots=dict(file='audio-samples/redirect-before-after.bin',record_stride=288,bytes=len(states),sha256=sha(states)),
  code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x722F0,0x724D8),)])
 for s in [*entries,*maps.values(),*samples.values()]:
  path=src/s['file'];path.parent.mkdir(parents=True,exist_ok=True)
  if 'raw_hex' in s:b=bytes.fromhex(s['raw_hex'])
  else:off=s['pointer']-0x8000000;b=rom[off:off+s['bytes']]
  path.write_bytes(b)
 (src/data['snapshots']['file']).write_bytes(states);data['summary']=summarize(data);return data


def validate(root,d,src=None):
 audio=read(root/'art/library/audio-index.json');prefix=read(root/'art/library/audio-sequences.json')
 if d['schema_version']!=1 or d['rom_sha256']!=audio['rom_sha256'] or d['audio_index_sha256']!=digest(root/'art/library/audio-index.json') or d['audio_sequences_sha256']!=digest(root/'art/library/audio-sequences.json') or d['contract']!=scope():raise ValueError('wrong audio sample scope/source')
 banks=sorted({h['bank_pointer_candidate']-0x8000000 for h in audio['tables']['headers'] if h['count_byte']})
 if [b['rom_offset'] for b in d['banks']]!=banks:raise ValueError('wrong original bank candidates')
 descriptors={x['pointer']:x for x in d['descriptors']};maps={x['pointer']:x for x in d['keymaps']};headers={x['pointer']:x['raw_hex'] for x in d['sample_header_candidates']};expected=[];used=set();refs={}
 if len(descriptors)!=len(d['descriptors']) or len(maps)!=len(d['keymaps']):raise ValueError('duplicate sample source')
 for b in d['banks']:
  raw=bytes.fromhex(b['raw_hex'])
  if len(raw)!=1536 or b['sha256']!=sha(raw):raise ValueError('wrong bounded bank bytes')
  for i in range(128):
   ptr=0x8000000+b['rom_offset']+i*12;r=raw[i*12:i*12+12];used.add(ptr)
   if descriptors.get(ptr,{}).get('raw_hex')!=r.hex():raise ValueError('wrong bank descriptor link')
   if r[0] in (64,128):
    for pitch in range(128):
     index=bytes.fromhex(maps[struct.unpack_from('<I',r,8)[0]]['raw_hex'])[pitch] if r[0]==64 else pitch
     child=struct.unpack_from('<I',r,4)[0]+index*12;entry=descriptors.get(child)
     if entry is None:raise ValueError('missing redirect child source')
     childraw=bytes.fromhex(entry['raw_hex']);rejected=bool(childraw[0]&0xC0);o=len(expected)*288;row=dict(snapshot_offset=o,bank=b['rom_offset'],selector=i,pitch=pitch,index=index,child_pointer=child,child_hex=childraw.hex(),rejected=rejected)
     if not rejected:row.update(resolved_pointer=child,resolved_hex=childraw.hex(),resolved_pitch=childraw[1] if r[0]&0x80 else pitch)
     expected.append(row);used.add(child)
 if used!=set(descriptors) or len(expected)!=len(d['grid']):raise ValueError('wrong redirect/candidate coverage')
 for want,actual in zip(expected,d['grid']):
  if any(actual.get(k)!=v for k,v in want.items()):raise ValueError('original redirect decision differs')
 for x in d['descriptors']:
  raw=bytes.fromhex(x['raw_hex']);kind,sample,n=classify(raw,headers)
  if len(raw)!=12 or x['kind']!=kind or x['sample_pointer']!=sample:raise ValueError('wrong sample candidate classification')
  if n is not None:refs.setdefault(sample,[]).append(x['pointer'])
 if [s['pointer'] for s in d['samples']]!=list(refs):raise ValueError('incomplete original sample sources')
 for s in d['samples']:
  kind,ptr,n=classify(bytes.fromhex(descriptors[refs[s['pointer']][0]]['raw_hex']),headers)
  if s['kind']!=kind or s['bytes']!=n or s['descriptor_references']!=refs[ptr] or s['id']!=f'audio.sample.{ptr-0x8000000:08X}' or s['file']!=f'audio-samples/raw/{ptr-0x8000000:08X}.bin':raise ValueError('wrong sample range or references')
  if kind=='pcm_s8' and s['header_hex']!=headers[ptr]:raise ValueError('wrong raw PCM header')
 for old in prefix['descriptors']:
  if descriptors.get(old['source_pointer'],{}).get('raw_hex')!=old['raw_hex']:raise ValueError('missing native observed descriptor')
 for m in d['keymaps']:
  raw=bytes.fromhex(m['raw_hex'])
  if len(raw)!=128 or sha(raw)!=m['sha256']:raise ValueError('wrong bounded keymap bytes')
 if d['snapshots']['bytes']!=len(expected)*288 or d['snapshots']['record_stride']!=288 or d['summary']!=summarize(d):raise ValueError('wrong sample archive/summary')
 if src:
  for entry in [*d['banks'],*d['keymaps'],*d['samples'],d['snapshots']]:
   raw=(src/entry['file']).read_bytes()
   if sha(raw)!=entry['sha256'] or ('bytes' in entry and len(raw)!=entry['bytes']):raise ValueError('audio sample file hash/size mismatch')
  states=(src/d['snapshots']['file']).read_bytes()
  for row in d['grid']:
   o=row['snapshot_offset'];a=states[o:o+144];b=states[o+144:o+288]
   if sha(a)!=row['before_sha256'] or sha(b)!=row['after_sha256'] or a[:64]!=bytes(64) or a[64+0x24:64+0x30]!=bytes.fromhex(descriptors[0x8000000+row['bank']+row['selector']*12]['raw_hex']):raise ValueError('wrong native redirect state snapshot')


def report(d):
 s=d['summary'];return f'''# 原音色候选与样本字节

由原头部关联的 {s['bank_candidates']} 个 bank，各观察 128 个候选编号，共 {s['program_candidates']} 项。128 是本次候选范围，未证实原物理 bank 总长度；键映射也只观察 128 字节窗口，不当成已证实表长。

原 722F0 对九个重定向候选各输入键值 0..127，执行到原 7238C 或拒绝分支 7236E，共 {s['native_redirect_cases']} 例，原程序拒绝 {s['rejected_redirects']} 例。保存原 parent/child、键索引、拒绝与解析后字段、player 64 和 track 80 字节完整前后状态。原通道分配隔离，未发声。

共 {s['candidate_descriptor_windows']} 个 12 字节候选窗口；包括原程序读取的区域，不能一律称为有效乐器。{s['unresolved_candidates']} 个类型/头部未解释候选单独保留。候选区可能涉及非音色数据，未因工具静默跳过而删除。

- 94 个有界 signed 8-bit PCM 源，保存原 16 字节头部及原有效载荷。
- 8 个 16 字节四位短波形源，保留原字节。
- 合计 {s['sample_sources']} 个不同 ROM 源、{s['original_sample_bytes']} 原字节，记录所有描述引用与 SHA256。
- 方波/噪声为硬件型描述，未从工具外部录音伪造原 ROM 样本。

本批没有渲染音频，未验证原采样播放频率、混音、包络听感或完整覆盖。PCM 头部频率字原样保存，未直接当成 WAV Hz。原前段观察到的 103 个描述源均保持字节一致。

`audio-samples/raw/` 是原字节；查看页仅检索来源。机器数据：[audio-samples.json](audio-samples.json)。Demo 未更改。
'''


def preview(src,d):
 payload=json.dumps(d,ensure_ascii=False).replace('<','\\u003c');target=src/'audio-samples'
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原音色样本来源</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}td{padding:6px;border-bottom:1px solid #456}pre{white-space:pre-wrap}</style><h1>原音色与样本来源</h1><p><a href="../index.html">返回素材库</a> · 有界候选；通道分配隔离，未渲染声音。</p><input id="query" placeholder="sample 编号、pcm_s8、wave_4bit"><p id="count"></p><table><tbody id="rows"></tbody></table><details><summary>拒绝与未解释候选</summary><pre id="pending"></pre></details><script id="data" type="application/json">'''+payload+'''</script><script>const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);function filter(){const q=$('query').value.trim().toLowerCase(),rows=data.samples.filter(s=>(s.id+' '+s.kind).toLowerCase().includes(q));$('count').textContent=rows.length+' / '+data.samples.length;$('rows').innerHTML=rows.map(s=>`<tr><td>${s.id}</td><td>${s.kind}</td><td>${s.bytes} bytes</td><td>${s.descriptor_references.length} refs</td><td><a href="../${s.file}">原字节</a></td></tr>`).join('')}function pending(){$('pending').textContent=JSON.stringify({rejected:data.grid.filter(r=>r.rejected),unresolved:data.descriptors.filter(r=>r.kind.startsWith('unresolved'))},null,2)}$('query').addEventListener('input',filter);filter();pending();</script></html>'''
 (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
 if args.check and args.rom:parser.error('--check cannot execute ROM')
 if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
 root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-samples.json';d=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,d,args.src);text=report(d)
 if args.check:
  if path.with_name('AUDIO-SAMPLES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale audio-sample report')
 else:
  path.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-SAMPLES.md').write_text(text,encoding='utf-8');preview(args.src,d)
 print('AUDIO_SAMPLES: PASSED '+json.dumps(d['summary'],sort_keys=True))


if __name__=='__main__':main()
