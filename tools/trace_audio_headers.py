#!/usr/bin/env python3
"""Verify original driver header reads and preserve every controlled state write."""
import argparse
from collections import Counter
import json,struct
from pathlib import Path
try:
    from .catalog_people_ui import read,digest
    from .catalog_map_attributes import sha
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_map_attributes import sha
    from investigate_original_gaps import LoaderProbe

PLAYER=0x2200000
TRACKS=0x2210000
SOUND=0x2220000
MAGIC=0x68736D53
REGIONS=[(PLAYER,64),(TRACKS,16*80),(SOUND,1024)]
TOTAL=sum(n for _,n in REGIONS)
RECORD=struct.Struct('<BHBII') # region, byte offset, width, value, original PC


def specs(headers):
    rows=[]
    for h in headers:
        for capacity in (0,1,16):rows.append(dict(header_id=h['id'],profile='capacity',capacity=capacity,protected=0,old_priority=165,bad_magic=None))
        for priority in (0,h['header_bytes'][2],255):rows.append(dict(header_id=h['id'],profile='priority',capacity=16,protected=1,old_priority=priority,bad_magic=None))
        for bad in (0,MAGIC+1):rows.append(dict(header_id=h['id'],profile='signature',capacity=16,protected=0,old_priority=165,bad_magic=bad))
    return rows


def initial(h,s):
    player=bytearray(b'\xA5'*64);struct.pack_into('<I',player,0,0x8000000+h['rom_offset'] if s['protected'] else 0);struct.pack_into('<I',player,4,0);player[8]=s['capacity'];player[9]=s['old_priority'];player[11]=s['protected'];struct.pack_into('<I',player,0x2C,TRACKS);struct.pack_into('<I',player,0x34,MAGIC if s['bad_magic'] is None else s['bad_magic'])
    tracks=bytearray(b'\x5A'*(16*80))
    for i in range(16):tracks[i*80]=0xC0 if s['protected'] else 0x80;struct.pack_into('<I',tracks,i*80+0x20,0);struct.pack_into('<I',tracks,i*80+0x40,0xBAD0000+i)
    sound=bytearray(1024);struct.pack_into('<I',sound,0,MAGIC);sound[5]=0x55
    return [bytes(player),bytes(tracks),bytes(sound)]


def pack_trace(records):return b''.join(RECORD.pack(*r) for r in records)


def model(h,s):
    before=initial(h,s);after=[bytearray(b) for b in before];records=[];accepted=s['bad_magic'] is None and (not s['protected'] or s['old_priority']<=h['header_bytes'][2])
    def write(region,offset,width,value,pc):
        after[region][offset:offset+width]=value.to_bytes(width,'little');records.append([region,offset,width,value,pc])
    if accepted:
        for offset,width,value,pc in [(0x34,4,MAGIC+1,0x8072E5A),(4,4,0,0x8072E5E),(0,4,0x8000000+h['rom_offset'],0x8072E60),(0x30,4,h['bank_pointer_candidate'],0x8072E64),(9,1,h['header_bytes'][2],0x8072E66),(0xC,4,0,0x8072E68),(0x1C,2,150,0x8072E6C),(0x20,2,150,0x8072E6E),(0x1E,2,256,0x8072E72),(0x22,2,0,0x8072E74),(0x24,2,0,0x8072E76)]:write(0,offset,width,value,pc)
        for i in range(s['capacity']):
            write(1,i*80+0x20,4,0,0x80722B2)
            if i<h['count_byte']:
                write(1,i*80,1,0xC0,0x8072E94);write(1,i*80+0x20,4,0,0x8072E98);write(1,i*80+0x40,4,h['track_pointer_candidates'][i],0x8072EA4)
            else:write(1,i*80,1,0,0x8072ECA)
        if h['header_bytes'][3]&0x80:
            write(2,0,4,MAGIC+1,0x8072B7E);write(2,5,1,h['header_bytes'][3]&0x7F,0x8072B8C);write(2,0,4,MAGIC,0x8072BEC)
        write(0,0x34,4,MAGIC,0x8072EE8)
    after=[bytes(b) for b in after]
    return before,after,records,dict(accepted=bool(accepted),active_track_prefix=min(s['capacity'],h['count_byte']) if accepted else None,
        release_track_indices=list(range(s['capacity'])) if accepted else [],mode_parameters=[h['header_bytes'][3]] if accepted and h['header_bytes'][3]&0x80 else [],
        player_after_hex=after[0].hex(),track_status_after=[after[1][i*80] for i in range(16)],track_pointers_after=[struct.unpack_from('<I',after[1],i*80+0x40)[0] for i in range(16)],mode_after_byte=after[2][5],mmio_writes=[])


class Probe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.p=p=LoaderProbe(rom);self.active=False;self.records=[];self.accepted=False;self.release=[];self.modes=[];self.mmio=[]
        def store(cpu,access,address,size,value,unused):
            if not self.active:return
            for i,(start,n) in enumerate(REGIONS):
                if start<=address<start+n:
                    if address+size>start+n:raise ValueError('audio header write crossed captured region')
                    self.records.append([i,address-start,size,value,cpu.reg_read(p.pc)]);return
            if 0x4000000<=address<0x4001000:self.mmio.append([address,size,value,cpu.reg_read(p.pc)])
        def code(cpu,address,size,unused):
            if address==0x8072E56:self.accepted=True
            elif address==0x807227C:
                index=(cpu.reg_read(p.regs[1])-TRACKS)//80
                if cpu.reg_read(p.regs[0])!=PLAYER or not 0<=index<16:raise ValueError('unexpected track release call')
                self.release.append(index)
            else:self.modes.append(cpu.reg_read(p.regs[0]))
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)
        for address in (0x8072E56,0x807227C,0x8072B6C):p.cpu.hook_add(UC_HOOK_CODE,code,begin=address,end=address)

    def run(self,h,s):
        p=self.p;before,wanted,records,evidence=model(h,s)
        for (address,_),raw in zip(REGIONS,before):p.cpu.mem_write(address,raw)
        p.cpu.mem_write(0x3007FF0,struct.pack('<I',SOUND));self.records.clear();self.release.clear();self.modes.clear();self.mmio.clear();self.accepted=False;self.active=True
        try:p.call(0x8072E14,[PLAYER,0x8000000+h['rom_offset']])
        finally:self.active=False
        actual=[bytes(p.cpu.mem_read(address,n)) for address,n in REGIONS]
        observed=dict(accepted=self.accepted,active_track_prefix=min(s['capacity'],h['count_byte']) if self.accepted else None,release_track_indices=list(self.release),mode_parameters=list(self.modes),
            player_after_hex=actual[0].hex(),track_status_after=[actual[1][i*80] for i in range(16)],track_pointers_after=[struct.unpack_from('<I',actual[1],i*80+0x40)[0] for i in range(16)],mode_after_byte=actual[2][5],mmio_writes=list(self.mmio))
        if actual!=wanted or self.records!=records or observed!=evidence:raise ValueError(f'native audio header result/trace differs: {s}')
        return before,actual,list(self.records),observed


def build(root,rom,src):
    audio=read(root/'art/library/audio-index.json')
    if sha(rom)!=audio['rom_sha256']:raise ValueError('wrong ROM')
    headers={h['id']:h for h in audio['tables']['headers']};probe=Probe(rom);cases=[];traces=[];lookup={};archive=bytearray();trace_archive=bytearray();target=src/'audio-headers';target.mkdir(parents=True,exist_ok=True)
    for s in specs(audio['tables']['headers']):
        before,after,records,evidence=probe.run(headers[s['header_id']],s);trace_raw=pack_trace(records);key=sha(trace_raw)
        if key not in lookup:
            ident=f'audio.header.write.{len(traces):03d}';lookup[key]=ident;traces.append(dict(id=ident,records=records,sha256=key,offset=len(trace_archive),bytes=len(trace_raw)));trace_archive.extend(trace_raw)
        a=b''.join(before);b=b''.join(after);offset=len(archive);archive.extend(a+b)
        cases.append(dict(id=f'audio.header.case.{len(cases):04d}',input=s,**evidence,trace_id=lookup[key],snapshot_offset=offset,before_sha256=sha(a),after_sha256=sha(b)))
        if len(cases)%200==0:print(f'AUDIO_HEADERS: {len(cases)} original cases and store traces verified',flush=True)
    (target/'state-before-after.bin').write_bytes(archive);(target/'unique-write-traces.bin').write_bytes(trace_archive)
    data=dict(schema_version=1,rom_sha256=sha(rom),audio_index_sha256=digest(root/'art/library/audio-index.json'),contract=contract(),cases=cases,traces=traces,
        snapshots=dict(file='audio-headers/state-before-after.bin',record_stride=TOTAL*2,bytes=len(archive),sha256=sha(archive)),trace_archive=dict(file='audio-headers/unique-write-traces.bin',bytes=len(trace_archive),sha256=sha(trace_archive)),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x7227C,0x722C0),(0x72B6C,0x72C00),(0x72E14,0x72EF4))]);data['summary']=summarize(data);return data


def contract():return dict(native_start=0x8072E14,native_release=0x807227C,native_mode=0x8072B6C,isolated_native_calls=[],sound_state_global=0x3007FF0,
    regions=[dict(id=i,address=a,bytes=n) for i,(a,n) in enumerate(REGIONS)],track_stride=80,captured_track_slots=16,signature=MAGIC,old_channel_chains_zero=True,
    original_player_size_verified=False,complete_engine_initialization_verified=False,active_mixer_channel_release_verified=False,sequence_steps_executed=False,audio_rendered=False,mode_byte_auditory_meaning_verified=False,
    trace_record='<BHBII: region, offset, width, value, PC',demo_changed=False)


def summarize(data):
    traces={t['id']:t for t in data['traces']};return dict(native_cases=len(data['cases']),profiles=dict(sorted(Counter(c['input']['profile'] for c in data['cases']).items())),headers=len({c['input']['header_id'] for c in data['cases']}),
        accepted=sum(c['accepted'] for c in data['cases']),rejected=sum(not c['accepted'] for c in data['cases']),unique_write_traces=len(traces),
        original_store_records=sum(len(traces[c['trace_id']]['records']) for c in data['cases']),release_calls=sum(len(c['release_track_indices']) for c in data['cases']),mode_calls=sum(len(c['mode_parameters']) for c in data['cases']))


def validate(root,data):
    audio=read(root/'art/library/audio-index.json')
    if data['schema_version']!=1 or data['rom_sha256']!=audio['rom_sha256'] or data['audio_index_sha256']!=digest(root/'art/library/audio-index.json') or data['contract']!=contract():raise ValueError('unsupported audio-header scope or source')
    headers={h['id']:h for h in audio['tables']['headers']};rows=specs(audio['tables']['headers']);traces={t['id']:t for t in data['traces']};archive=bytearray();trace_archive=bytearray();used=set()
    if len(data['cases'])!=len(rows) or len(traces)!=len(data['traces']):raise ValueError('incomplete header case/trace coverage')
    for i,t in enumerate(data['traces']):
        raw=pack_trace(t['records'])
        if t['id']!=f'audio.header.write.{i:03d}' or t['sha256']!=sha(raw) or t['offset']!=len(trace_archive) or t['bytes']!=len(raw):raise ValueError('wrong original header trace archive')
        trace_archive.extend(raw)
    for i,(c,s) in enumerate(zip(data['cases'],rows)):
        if c['id']!=f'audio.header.case.{i:04d}' or c['input']!=s:raise ValueError('wrong header input/order')
        before,after,records,evidence=model(headers[s['header_id']],s);trace=traces.get(c['trace_id']);used.add(c['trace_id']);a=b''.join(before);b=b''.join(after)
        if trace is None or trace['records']!=records or any(c[k]!=v for k,v in evidence.items()):raise ValueError('native header decision/state/write mismatch')
        if c['snapshot_offset']!=len(archive) or c['before_sha256']!=sha(a) or c['after_sha256']!=sha(b):raise ValueError('wrong complete header snapshots')
        archive.extend(a+b)
    if used!=set(traces) or data['snapshots']!=dict(file='audio-headers/state-before-after.bin',record_stride=TOTAL*2,bytes=len(archive),sha256=sha(archive)) or data['trace_archive']!=dict(file='audio-headers/unique-write-traces.bin',bytes=len(trace_archive),sha256=sha(trace_archive)) or data['summary']!=summarize(data):raise ValueError('wrong header archive/summary')


def report(data):
    s=data['summary'];return f'''# 原驱动读取音频头部

对 {s['headers']} 个不同原头部执行 {s['native_cases']} 个原 0x08072E14 用例，内部原 7227C 和 72B6C 均实际执行，没有固定返回替身。逐字节比较 player 64 字节、16 个轨道区域各 80 字节、全局声音状态 1,024 字节；这些是受控捕获范围，不是完整原结构大小断言。

- capacity 0/1/16：活动轨道前缀为 min(头部首字节,capacity)，状态 C0、+20 清零、+40 读取头部 +8 起各指针。余下容量内轨道清状态，旧指针等字段保留；容量外保持原字节。
- 头部 +4 字复制到 player+30，第三字节进入 +9；原状态字与若干半字重置。被保护输入中，旧优先字节更高会拒绝；签名字不匹配也拒绝。总接受 {s['accepted']} 例、拒绝 {s['rejected']} 例，拒绝的三个区域都不变。
- 第四字节高位设置时，原 72B6C 将低七位写到全局状态 +5，不在本批赋听觉效果名称。控制状态和签名字恢复也完整记录。
- 共 {s['original_store_records']} 条原写入、{s['release_calls']} 次原释放辅助调用、{s['mode_calls']} 次原模式调用，保存 {s['unique_write_traces']} 组不同写入轨迹，位置、值、宽度和 PC 逐条核对。本批输入未产生 MMIO 写入。

## 限制与文件

旧混音通道链指针设为零，未验证活动混音通道的释放。03007FF0 指向受控声音状态，不是完整音频引擎初始化；未推进序列、提取音色/样本或渲染声音。该入口验证头部读取与状态准备，Demo 未更改。

整理包 `audio-headers/` 保存逐例完整前后状态和去重原写入轨迹。每例状态顺序为 player、轨道、全局，前态三块接后态三块；总步长 {TOTAL*2} 字节。写入轨迹 little-endian `<BHBII`：区域编号、字节偏移、宽度、值、原 PC。

机器数据：[audio-headers.json](audio-headers.json)。查看页显示轨道槽状态/指针和原写入记录，不提供伪造音频。
'''


def preview(src,data):
    target=src/'audio-headers';payload=json.dumps(data,ensure_ascii=False).replace('<','\\u003c')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原音频头部读取</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}input{padding:8px;width:400px}select{width:850px;max-width:100%}pre{white-space:pre-wrap}td{padding:5px;border-bottom:1px solid #456}</style><h1>原驱动读取头部</h1><p><a href="../index.html">返回素材库</a> · <a href="../audio-index/index.html">原音频索引</a> · 受控引擎状态与空旧通道链；未执行序列或声音渲染。</p><input id="query" placeholder="header 编号、capacity、priority、signature"><p id="count"></p><select id="case"></select><p id="decision"></p><table><thead><tr><th>槽</th><th>原后态字节</th><th>原后态指针</th></tr></thead><tbody id="tracks"></tbody></table><pre id="evidence"></pre><h2>逐条原写入</h2><pre id="writes"></pre><script id="data" type="application/json">'+payload+'</script><script>const data=JSON.parse(document.getElementById("data").textContent),$=id=>document.getElementById(id);let selected=[];function show(){const c=selected[$("case").selectedIndex];$("evidence").textContent=JSON.stringify(c||null,null,2);$("tracks").innerHTML=c?c.track_status_after.map((s,i)=>`<tr><td>${i}</td><td>0x${s.toString(16)}</td><td>0x${c.track_pointers_after[i].toString(16)}</td></tr>`).join(""):"";$("decision").textContent=c?(c.accepted?"原入口接受；仍未开始序列推进":"原入口拒绝；受控状态不变"):"";const t=c?data.traces.find(t=>t.id===c.trace_id):null;$("writes").textContent=t?JSON.stringify(t.records.map(r=>({region:r[0],offset:"0x"+r[1].toString(16),width:r[2],value:"0x"+r[3].toString(16),pc:"0x"+r[4].toString(16)})),null,2):""}function filter(){const q=$("query").value.trim().toLowerCase();selected=data.cases.filter(c=>!q||(["capacity","priority","signature"].includes(q)?c.input.profile===q:c.id.includes(q)||JSON.stringify(c.input).toLowerCase().includes(q)));$("case").replaceChildren();for(const c of selected){const o=document.createElement("option");o.textContent=c.id+" · "+JSON.stringify(c.input);$("case").append(o)}$("count").textContent=`${selected.length} / ${data.cases.length} 个原用例`;show()}$("query").addEventListener("input",filter);$("case").onchange=show;filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-headers.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('AUDIO-HEADERS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale audio-header report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-HEADERS.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('AUDIO_HEADERS: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
