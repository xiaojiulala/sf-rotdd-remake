#!/usr/bin/env python3
"""Inventory original audio pointer tables and verify bounded native routing."""
import argparse
from collections import Counter,defaultdict
import itertools,json,struct
from pathlib import Path
try:
    from .catalog_people_ui import read,digest
    from .catalog_map_attributes import sha
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_map_attributes import sha
    from investigate_original_gaps import LoaderProbe

MANAGER=0x2200000


def capture_tables(rom):
    word=lambda at:struct.unpack_from('<I',rom,at)[0]
    players_at=word(0x726D4)-0x8000000;driver_at=word(0x726D8)-0x8000000;music_at=word(0x210E4)-0x8000000;effects_at=word(0x21270)-0x8000000
    if word(0x72840)!=4 or players_at!=word(0x2126C)-0x8000000 or players_at!=word(0x210E8)-0x8000000:raise ValueError('unexpected player table anchors')
    players=[dict(index=i,raw_hex=rom[players_at+i*12:players_at+(i+1)*12].hex(),target_pointer=word(players_at+i*12)) for i in range(4)]
    rows=[]
    for index in range(4096):
        at=driver_at+index*8;header,player,extra=struct.unpack_from('<IHH',rom,at)
        if not 0x8000000<=header<=0x8000000+len(rom)-8 or player>=4:
            boundary=dict(index=index,rom_offset=at,raw_hex=rom[at:at+8].hex());break
        rows.append(dict(index=index,header_rom_offset=header-0x8000000,player=player,extra_halfword=extra,raw_hex=rom[at:at+8].hex()))
    else:raise ValueError('audio candidate scan did not reach a bounded boundary')
    def wrapper(at,count):return [dict(index=i,header_rom_offset=word(at+i*8)-0x8000000,parameter_word=word(at+i*8+4),raw_hex=rom[at+i*8:at+(i+1)*8].hex()) for i in range(count)]
    music=wrapper(music_at,34);effects=wrapper(effects_at,87)
    headers=[];uses=defaultdict(list)
    for kind,records in [('driver',rows),('music',music),('effect',effects)]:
        for row in records:uses[row['header_rom_offset']].append(dict(kind=kind,index=row['index']))
    for at,refs in sorted(uses.items()):
        if not 0<=at<=len(rom)-8:raise ValueError('wrapper header outside ROM')
        count=rom[at]
        if count>16:raise ValueError('candidate header exceeds this inventory scope')
        raw=rom[at:at+8+count*4];bank=word(at+4);tracks=list(struct.unpack_from('<'+'I'*count,rom,at+8))
        if any(not 0x8000000<=p<0x8000000+len(rom) for p in tracks):raise ValueError('candidate track pointer outside ROM')
        headers.append(dict(id=f'audio.header.{at:08X}',rom_offset=at,raw_hex=raw.hex(),sha256=sha(raw),count_byte=count,header_bytes=list(raw[:4]),bank_pointer_candidate=bank,
            bank_pointer_in_rom=0x8000000<=bank<0x8000000+len(rom),track_pointer_candidates=tracks,source_uses=refs,official_name=None,file=f'audio-index/headers/{at:08X}.bin'))
    return dict(player_table=dict(rom_offset=players_at,stride=12,records=players),driver_candidates=dict(rom_offset=driver_at,stride=8,records=rows,first_nonmatching=boundary),
        music_wrapper=dict(rom_offset=music_at,tested_table_ids=[0,33],control_id=34,records=music),effect_wrapper=dict(rom_offset=effects_at,maximum_selected_id=86,stop_probe_id=87,records=effects),headers=headers)


def specs():return [('effect',dict(enabled=e,channel=c,id=i)) for e,c,i in itertools.product((0,1),range(3),range(88))]+[('music',dict(enabled=e,cached=c,id=i)) for e,c,i in itertools.product((0,1),(False,True),range(35))]+[('driver',dict(input_id=i+a,effective_id=i)) for a,i in itertools.product((0,0x10000),range(163))]


def expected(tables,kind,s):
    before=bytearray(0x30);events=[];writes=[];player=tables['player_table']['records']
    if kind in ('effect','music'):struct.pack_into('<I',before,8,s['enabled'])
    if kind=='effect':
        target=player[s['channel']+1]['target_pointer']
        if s['enabled']:
            if s['id']>86:events=[dict(function=0x8072EF8,args=[target])]
            else:
                row=tables['effect_wrapper']['records'][s['id']];events=[dict(function=0x8072E14,args=[target,0x8000000+row['header_rom_offset']]),dict(function=0x80212F4,args=[MANAGER,s['channel'],row['parameter_word']])]
    elif kind=='music':
        ident=s['id'];struct.pack_into('<I',before,4,ident if s['cached'] else 0xffffffff)
        if ident==34:events=[dict(function=0x802117C,args=[MANAGER,1,1000])]
        else:
            row=tables['music_wrapper']['records'][ident];events=([dict(function=0x8072E14,args=[player[0]['target_pointer'],0x8000000+row['header_rom_offset']])] if not s['cached'] else [])+[dict(function=0x80211C4,args=[MANAGER,row['parameter_word']])]
        writes=[dict(offset=4,size=4,value=ident,pc=0x802110A)]
    else:
        row=tables['driver_candidates']['records'][s['input_id']&0xffff];events=[dict(function=0x8072E14,args=[player[row['player']]['target_pointer'],0x8000000+row['header_rom_offset']])]
    after=bytearray(before)
    for w in writes:struct.pack_into('<I',after,w['offset'],w['value'])
    return bytes(before),bytes(after),dict(events=events,writes=writes)


class Probe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.p=p=LoaderProbe(rom);self.events=[];self.writes=[];self.active=False
        def hook(cpu,address,size,unused):
            argc=1 if address==0x8072EF8 else 3 if address in (0x802117C,0x80212F4) else 2
            self.events.append(dict(function=address,args=[cpu.reg_read(p.regs[i]) for i in range(argc)]));cpu.reg_write(p.regs[0],0);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        def store(cpu,access,address,size,value,unused):
            if self.active and MANAGER<=address<MANAGER+0x30:self.writes.append(dict(offset=address-MANAGER,size=size,value=value,pc=cpu.reg_read(p.pc)))
        for address in (0x8072E14,0x8072EF8,0x80211C4,0x802117C,0x80212F4):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,store)

    def run(self,tables,kind,s):
        before,wanted,evidence=expected(tables,kind,s);p=self.p;p.cpu.mem_write(MANAGER,before);self.events.clear();self.writes.clear();self.active=True
        try:
            if kind=='effect':p.call(0x8021230,[MANAGER,s['id'],s['channel']])
            elif kind=='music':p.call(0x80210AC,[MANAGER,s['id']])
            else:p.call(0x80726B0,[s['input_id']])
        finally:self.active=False
        after=bytes(p.cpu.mem_read(MANAGER,0x30));observed=dict(events=list(self.events),writes=list(self.writes))
        if after!=wanted or observed!=evidence:raise ValueError(f'native audio routing mismatch: {kind} {s}')
        return before,after,observed


def build(root,rom,src):
    if sha(rom)!=read(root/'art/library/original-classification.json')['rom_sha256']:raise ValueError('wrong ROM')
    tables=capture_tables(rom)
    if len(tables['driver_candidates']['records'])!=163:raise ValueError('driver candidate prefix changed; review scope before routing')
    probe=Probe(rom);cases=[];snapshots=bytearray();target=src/'audio-index';(target/'headers').mkdir(parents=True,exist_ok=True)
    for kind,s in specs():
        before,after,e=probe.run(tables,kind,s);offset=len(snapshots);snapshots.extend(before+after);cases.append(dict(id=f'audio.route.{len(cases):04d}',kind=kind,input=s,**e,snapshot_offset=offset,before_sha256=sha(before),after_sha256=sha(after)))
    raw=bytes(snapshots);(target/'managers-before-after.bin').write_bytes(raw)
    for name,key in [('players','player_table'),('driver-candidates','driver_candidates'),('music-wrapper','music_wrapper'),('effect-wrapper','effect_wrapper')]:
        (target/(name+'.bin')).write_bytes(b''.join(bytes.fromhex(r['raw_hex']) for r in tables[key]['records']))
    (target/'first-nonmatching-row.bin').write_bytes(bytes.fromhex(tables['driver_candidates']['first_nonmatching']['raw_hex']))
    for h in tables['headers']:(src/h['file']).write_bytes(bytes.fromhex(h['raw_hex']))
    data=dict(schema_version=1,rom_sha256=sha(rom),classification_sha256=digest(root/'art/library/original-classification.json'),contract=contract(),tables=tables,cases=cases,
        snapshots=dict(file='audio-index/managers-before-after.bin',record_stride=96,bytes=len(raw),sha256=sha(raw)),code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in ((0x210AC,0x21118),(0x21230,0x21290),(0x726B0,0x726DC),(0x7281C,0x72848))]);data['summary']=summarize(data);return data


def contract():return dict(effect_wrapper=0x8021230,music_wrapper=0x80210AC,driver_index_entry=0x80726B0,player_count_literal=0x72840,driver_candidate_tested_range=[0,162],driver_input_low16_only=True,
    music_physical_table_length_verified=False,driver_physical_table_length_verified=False,extra_halfword_meaning_verified=False,header_structure='bounded prefix candidate: first 8 bytes plus count_byte * 4',
    header_count_zero_retained=True,header_bank_semantics_verified=False,sequence_commands_decoded=False,instruments_extracted=False,samples_extracted=False,playback_executed=False,official_names_assigned=False,
    isolated_calls=[0x8072E14,0x8072EF8,0x80211C4,0x802117C,0x80212F4],parameter_word_semantics_verified=False,demo_changed=False)


def summarize(data):
    t=data['tables'];return dict(driver_candidate_rows=len(t['driver_candidates']['records']),driver_repeated_header_bindings=len(t['driver_candidates']['records'])-len({r['header_rom_offset'] for r in t['driver_candidates']['records']}),music_table_rows_tested=len(t['music_wrapper']['records']),effect_selected_rows=len(t['effect_wrapper']['records']),
        unique_headers=len(t['headers']),zero_count_headers=sum(h['count_byte']==0 for h in t['headers']),track_pointer_candidates=sum(len(h['track_pointer_candidates']) for h in t['headers']),
        native_cases=len(data['cases']),kinds=dict(sorted(Counter(c['kind'] for c in data['cases']).items())),captured_calls=sum(len(c['events']) for c in data['cases']),manager_writes=sum(len(c['writes']) for c in data['cases']))


def validate(root,data):
    if data['schema_version']!=1 or data['contract']!=contract() or data['rom_sha256']!=read(root/'art/library/original-classification.json')['rom_sha256'] or data['classification_sha256']!=digest(root/'art/library/original-classification.json'):raise ValueError('unsupported audio-index scope or ROM')
    t=data['tables'];players=t['player_table'];driver=t['driver_candidates'];music=t['music_wrapper'];effects=t['effect_wrapper']
    if (players['rom_offset'],driver['rom_offset'],music['rom_offset'],effects['rom_offset'])!=(0x7C448,0x7C478,0x1F73A0,0x1F74B8):raise ValueError('wrong audio table anchors')
    if len(players['records'])!=4 or len(driver['records'])!=163 or len(music['records'])!=34 or len(effects['records'])!=87:raise ValueError('wrong bounded audio table coverage')
    if players['stride']!=12 or driver['stride']!=8 or music['tested_table_ids']!=[0,33] or music['control_id']!=34 or effects['maximum_selected_id']!=86 or effects['stop_probe_id']!=87:raise ValueError('unsupported audio table interpretation')
    for i,p in enumerate(players['records']):
        raw=bytes.fromhex(p['raw_hex'])
        if p['index']!=i or len(raw)!=12 or struct.unpack_from('<I',raw)[0]!=p['target_pointer']:raise ValueError('wrong player row')
    uses=defaultdict(list)
    for kind,records in [('driver',driver['records']),('music',music['records']),('effect',effects['records'])]:
        for i,r in enumerate(records):
            raw=bytes.fromhex(r['raw_hex'])
            if r['index']!=i or len(raw)!=8:raise ValueError('audio row identity/stride mismatch')
            if kind=='driver':
                pointer,player,extra=struct.unpack('<IHH',raw)
                if player!=r['player'] or player>=4 or extra!=r['extra_halfword']:raise ValueError('driver selector row mismatch')
            else:
                pointer,parameter=struct.unpack('<II',raw)
                if parameter!=r['parameter_word']:raise ValueError('wrapper parameter word mismatch')
            if pointer-0x8000000!=r['header_rom_offset']:raise ValueError('audio source pointer mismatch')
            uses[r['header_rom_offset']].append(dict(kind=kind,index=i))
    if driver['first_nonmatching']['index']!=163 or driver['first_nonmatching']['rom_offset']!=0x7C478+163*8:raise ValueError('wrong candidate boundary')
    pointer,player,_=struct.unpack('<IHH',bytes.fromhex(driver['first_nonmatching']['raw_hex']))
    if 0x8000000<=pointer<=0x8000000+17940992-8 and player<4:raise ValueError('candidate boundary still matches prefix rule')
    headers={h['rom_offset']:h for h in t['headers']}
    if len(headers)!=len(t['headers']) or set(headers)!=set(uses):raise ValueError('incomplete audio header/use inventory')
    for at,h in headers.items():
        raw=bytes.fromhex(h['raw_hex'])
        if len(raw)<8 or raw[0]>16 or len(raw)!=8+raw[0]*4:raise ValueError('header prefix evidence mismatch')
        count=raw[0];bank=struct.unpack_from('<I',raw,4)[0];tracks=list(struct.unpack_from('<'+'I'*count,raw,8))
        if count>16 or len(raw)!=8+count*4 or sha(raw)!=h['sha256'] or h['count_byte']!=count or h['header_bytes']!=list(raw[:4]) or h['bank_pointer_candidate']!=bank or h['bank_pointer_in_rom']!=(0x8000000<=bank<0x8000000+17940992) or h['track_pointer_candidates']!=tracks:raise ValueError('header prefix evidence mismatch')
        if h['id']!=f'audio.header.{at:08X}' or h['file']!=f'audio-index/headers/{at:08X}.bin' or h['source_uses']!=uses[at] or h['official_name'] is not None:raise ValueError('wrong header identity or invented name')
    spec=specs();archive=bytearray()
    if len(data['cases'])!=len(spec):raise ValueError('incomplete native audio routing coverage')
    for i,(c,(kind,s)) in enumerate(zip(data['cases'],spec)):
        before,after,evidence=expected(t,kind,s)
        if c['id']!=f'audio.route.{i:04d}' or c['kind']!=kind or c['input']!=s or any(c[k]!=v for k,v in evidence.items()):raise ValueError('native audio selection/call mismatch')
        if c['snapshot_offset']!=len(archive) or c['before_sha256']!=sha(before) or c['after_sha256']!=sha(after):raise ValueError('wrong audio manager snapshots')
        archive.extend(before+after)
    if data['snapshots']!=dict(file='audio-index/managers-before-after.bin',record_stride=96,bytes=len(archive),sha256=sha(archive)) or data['summary']!=summarize(data):raise ValueError('wrong audio archive/summary')


def report(data):
    s=data['summary'];return f'''# 原音频索引与选择路由

本批整理指针索引与原选择过程，尚未解码序列、音色、样本或播放声音。保留原字节和地址，不填正式曲名、时长，不称为完整音频库。

- 原 726B0 从 7C478 按 8 字节索引，+4 半字选择 7C448 的四个 12 字节目标项；+6 半字原样保留，不当成填充。连续 {s['driver_candidate_rows']} 项符合结构模式，第一不匹配项也保存。此模式边界不等于已证明的物理表长。
- 原音乐入口 210AC 测试 ID 0–33 的 {s['music_table_rows_tested']} 个表项，缓存相同时只请求参数处理，不重发驱动选择；ID 34 独立请求 (1,1000) 控制路径，不读取该音乐表项。没有上界检查的完整证明，不将 34 个测试项宣称为全部音乐。
- 原 21230 对 0–86 选择 {s['effect_selected_rows']} 个音效入口，三个 channel 使用 player 1–3；启用字段为零时不发请求，ID 87 测试走停止路径。参数字保持 u32，不推断时长、音量等单位。
- 共 {s['native_cases']} 个原用例：effect 528、music 140、driver 326。驱动测试还验证低 16 位索引截断。捕获 {s['captured_calls']} 个调用和 {s['manager_writes']} 个管理器写入；start/stop、控制和参数帮助函数被隔离，不执行实际播放。
- 合并 {s['unique_headers']} 个不同头部候选，driver 索引有 {s['driver_repeated_header_bindings']} 次重复头引用，保留别名与来源索引，保存 8+首字节×4 的有界原头部；其中 {s['zero_count_headers']} 项首字节为零，仍保留。{s['track_pointer_candidates']} 个轨迹指针仅作候选；bank 字未确认语义，非 ROM 值不自动修复。

## 文件与后续

`audio-index/` 保存四张原表、第一不匹配行、原头部及管理器前后快照。页面按稳定编号、类别和偏移查询，显示原头部、来源、轨迹地址和原路由记录，不提供伪造的音频预览。

接下来追真实驱动对头部与轨迹的读取、指令、循环、音色及样本来源，再做可验证的音频导出。当前图形资源分类不含这些新增音频候选，不能把旧图形资源数当作全 ROM 音频清单。Demo 未更改。

机器索引：[audio-index.json](audio-index.json)。
'''


def preview(src,data):
    target=src/'audio-index';payload=json.dumps(data,ensure_ascii=False).replace('<','\\u003c')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原音频索引</title><style>body{font:15px sans-serif;background:#171b22;color:#dce5ee;margin:24px}a{color:#acd5ff}input{padding:8px;width:360px}select{width:760px;max-width:100%}pre{white-space:pre-wrap}</style><h1>原音频索引与选择路由</h1><p><a href="../index.html">返回素材库</a> · 原索引和头部候选；尚未解码播放，无正式曲名与时长。</p><input id="query" placeholder="driver、music、effect、稳定编号或头部偏移"><p id="count"></p><select id="entry"></select><p><a id="binary">原头部字节</a></p><pre id="metadata"></pre><h2>原路由用例</h2><p id="casecount"></p><select id="case"></select><pre id="evidence"></pre><script id="data" type="application/json">'+payload+'</script><script>const data=JSON.parse(document.getElementById("data").textContent),$=id=>document.getElementById(id),rows=[...[...data.tables.driver_candidates.records].map(r=>({...r,kind:"driver"})),...data.tables.music_wrapper.records.map(r=>({...r,kind:"music"})),...data.tables.effect_wrapper.records.map(r=>({...r,kind:"effect"}))].map(r=>({...r,id:r.kind+"."+String(r.index).padStart(3,"0"),header:data.tables.headers.find(h=>h.rom_offset===r.header_rom_offset)}));let selected=[],cases=[];function show(){const r=selected[$("entry").selectedIndex];$("metadata").textContent=JSON.stringify(r||null,null,2);$("binary").hidden=!r;if(r)$("binary").href="../"+r.header.file}function showcase(){$("evidence").textContent=JSON.stringify(cases[$("case").selectedIndex]||null,null,2)}function filter(){const q=$("query").value.trim().toLowerCase();selected=rows.filter(r=>!q||r.id.includes(q)||r.header_rom_offset.toString(16).includes(q));cases=data.cases.filter(c=>!q||c.kind.includes(q)||c.id.includes(q));$("entry").replaceChildren();for(const r of selected){const o=document.createElement("option");o.textContent=r.id+" · ROM "+r.header_rom_offset.toString(16);$("entry").append(o)}$("case").replaceChildren();for(const c of cases){const o=document.createElement("option");o.textContent=c.id+" · "+c.kind+" · "+JSON.stringify(c.input);$("case").append(o)}$("count").textContent=`${selected.length} / ${rows.length} 个索引关联`;$("casecount").textContent=`${cases.length} / ${data.cases.length} 个原生用例`;show();showcase()}$("query").addEventListener("input",filter);$("entry").onchange=show;$("case").onchange=showcase;filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/audio-index.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('AUDIO-INDEX.md').read_text(encoding='utf-8')!=text:raise ValueError('stale audio-index report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('AUDIO-INDEX.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('AUDIO_INDEX: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
