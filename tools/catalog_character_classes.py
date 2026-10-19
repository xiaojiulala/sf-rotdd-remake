#!/usr/bin/env python3
"""Link native class descriptors and controlled promotion to original graphics."""
import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path
import struct
from PIL import Image
try:
    from .catalog_people_ui import read,digest
    from .catalog_initial_characters import InitialCharacterProbe,read_tokens
    from .catalog_text_pool import native_call,token_units
    from .catalog_name_glyphs import render
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_initial_characters import InitialCharacterProbe,read_tokens
    from catalog_text_pool import native_call,token_units
    from catalog_name_glyphs import render

BASE=0x1F2358
NAME_BASE=0x10BC
ACTOR_SIZE=0x158
STAT_CAPS={0x64:256,0x6C:255,0x70:99,0x74:99,0x78:99,0x80:100,0x84:100}

def sha(raw):return hashlib.sha256(raw).hexdigest()
def word(raw,offset):return struct.unpack_from('<I',raw,offset)[0]
def class_id(raw):return (word(raw,0x5C)-0x8000000-BASE)//8

def graphic_result(record,selected):
    return dict(battle_record_hex=record.hex(),appearance_selector=selected['native_class_query'],portrait_variant_selector=selected['native_variant_query'],
        map_resource_id=selected['map_resource_id'],portrait_resource_id=selected['portrait_resource_id'],battle_resource_id=selected['battle_resource_id'],
        presentation_record_hex=selected['presentation_record_hex'],native_default_state=selected['native_battle_state'],native_fallback_executed=selected['native_fallback_executed'])

class PromotionProbe:
    def __init__(self,rom,known):
        from unicorn import UC_HOOK_MEM_WRITE
        self.initial=InitialCharacterProbe(rom,known);self.p=p=self.initial.p;self.base=self.initial.manager+4;self.baseline=bytes(p.cpu.mem_read(self.base,33*ACTOR_SIZE));self.active=None;self.writes=[]
        def write(cpu,access,address,size,value,unused):
            if self.active is not None:
                if not self.active<=address<self.active+ACTOR_SIZE:raise ValueError('promotion wrote a different initialized slot')
                pc=cpu.reg_read(p.pc)-0x8000000
                if not 0<=pc<len(rom)-4:raise ValueError('non-ROM promotion write')
                self.writes.append(dict(offset=address-self.active,size=size,value=value,rom_pc=pc))
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,write,begin=self.base,end=self.base+33*ACTOR_SIZE-1)

    def descriptor(self,ident):
        p=self.p;obj=0x2046000;native_call(p,0x8037BE8,[obj,ident]);pointer=word(bytes(p.cpu.mem_read(obj,4)),0)
        index=native_call(p,0x8037BF8,[obj]);name=native_call(p,0x8037C3C,[obj]);predicate=native_call(p,0x8037C70,[obj]);native_call(p,0x8037C84,[obj]);target=native_call(p,0x8037BF8,[obj])
        if index!=ident or pointer!=0x8000000+BASE+ident*8:raise ValueError('native descriptor address mismatch')
        return pointer,name,predicate,target

    def run(self,ident,mode):
        p=self.p;p.cpu.mem_write(self.base,self.baseline);ptr=self.base+ident*ACTOR_SIZE
        if mode=='raw_level_10':p.cpu.mem_write(ptr+0x58,struct.pack('<I',10))
        _,record,selected=self.initial.inspect(ident);before=bytes(p.cpu.mem_read(ptr,ACTOR_SIZE))
        predicates=dict(descriptor=native_call(p,0x802B298,[ptr]),level=native_call(p,0x802B2A4,[ptr]))
        if not predicates['descriptor']:raise ValueError('promotion probe called on excluded descriptor')
        self.writes=[];self.active=ptr
        try:self.initial.call(0x802B2B8,[ptr],limit=1_000_000)
        finally:self.active=None
        transitioned=bytes(p.cpu.mem_read(ptr,ACTOR_SIZE));actor,after_record,after_selected=self.initial.inspect(ident)
        if actor!=transitioned:raise ValueError('post-query boundary changed before snapshot')
        queried=bytes(p.cpu.mem_read(ptr,ACTOR_SIZE))
        return before,transitioned,queried,predicates,graphic_result(record,selected),graphic_result(after_record,after_selected),self.writes

def build(root,rom,src):
    initial=read(root/'art/library/initial-characters.json');pool=read(root/'art/library/text-pool.json');classified=read(root/'art/library/original-classification.json')
    if sha(rom)!=initial['rom_sha256']:raise ValueError('ROM mismatch')
    probe=PromotionProbe(rom,{e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'});p=probe.p
    target=src/'character-classes';target.mkdir(parents=True,exist_ok=True);slots=[];descriptor_ids=set()
    for i,e in enumerate(initial['entries']):
        raw=probe.baseline[i*ACTOR_SIZE:(i+1)*ACTOR_SIZE];ident=class_id(raw);source=bytes.fromhex(e['initialization_table_raw_hex'])
        if ident!=source[1] or word(raw,0x5C)!=0x8000000+BASE+ident*8:raise ValueError('initial class source mismatch')
        ptr=probe.base+i*ACTOR_SIZE;descriptor=native_call(p,0x802B298,[ptr]);level=native_call(p,0x802B2A4,[ptr])
        descriptor_ids.add(ident);slots.append(dict(slot_id=i,initial_class_id=ident,raw_level=word(raw,0x58),initial_descriptor_predicate=descriptor,initial_level_predicate=level,
            initialization_table_rom_offset=e['initialization_table_rom_offset'],initialization_class_byte=source[1],name_image=f'name-glyphs/slot-{i:02d}-name.png',
            initial_graphics={k:e[k] for k in ('map_resource_id','portrait_resource_id','battle_resource_id')}))
    for ident in list(sorted(descriptor_ids)):descriptor_ids.add(probe.descriptor(ident)[3])
    descriptors=[]
    for ident in sorted(descriptor_ids):
        pointer,name,predicate,converted=probe.descriptor(ident);offset=name-0x8000000;tokens=read_tokens(rom,offset)
        ref=pool['entries'][NAME_BASE+ident]
        if ref['pointer_rom_offset']!=offset or token_units(bytes.fromhex(ref['tokens_hex']))!=tokens:raise ValueError('descriptor name source mismatch')
        descriptors.append(dict(class_id=ident,rom_offset=pointer-0x8000000,raw_hex=rom[pointer-0x8000000:pointer-0x8000000+8].hex(),
            name_string_id=NAME_BASE+ident,name_rom_offset=offset,name_tokens=tokens,name_image=f'character-classes/class-{ident:02d}-name.png',
            native_convertible=predicate,converted_class_id=converted,unicode_transcription=None))
    entries=[];traces=[];trace_lookup={};snapshots=bytearray();sites=set()
    for slot in slots:
        if not slot['initial_descriptor_predicate']:continue
        for mode in ('initial_level','raw_level_10'):
            before,after,queried,predicates,old_graphics,new_graphics,writes=probe.run(slot['slot_id'],mode)
            key=json.dumps(writes,sort_keys=True)
            if key not in trace_lookup:
                trace_lookup[key]=f'promotion.write.{len(traces):03d}';traces.append(dict(id=trace_lookup[key],writes=writes))
            sites.update(w['rom_pc'] for w in writes);offset=len(snapshots);snapshots.extend(before+after+queried)
            entries.append(dict(id=f'promotion.{slot["slot_id"]:02d}.{mode}',slot_id=slot['slot_id'],mode=mode,predicates_before=predicates,
                raw_level_before=word(before,0x58),class_before=class_id(before),class_after=class_id(after),
                before_hex=before.hex(),after_transition_hex=after.hex(),after_queries_hex=queried.hex(),snapshot_offset=offset,
                write_trace_id=trace_lookup[key],graphics_before=old_graphics,graphics_after=new_graphics))
    data=dict(schema_version=1,rom_sha256=initial['rom_sha256'],initial_characters_sha256=digest(root/'art/library/initial-characters.json'),text_pool_sha256=digest(root/'art/library/text-pool.json'),
        contract=dict(class_table_rom_offset=BASE,descriptor_stride=8,name_base_string_id=NAME_BASE,character_descriptor_offset=0x5C,
            native_descriptor_constructor=0x8037BE8,native_descriptor_conversion=0x8037C84,native_character_conversion=0x802B2B8,
            descriptor_gate=0x802B298,level_gate=0x802B2A4,character_size=ACTOR_SIZE,
            descriptor_coverage='closure of original initialized class IDs under native descriptor conversion',table_declared_length_verified=False,
            full_promotion_ui_rules_verified=False,gameplay_reachability_verified=False,seeded_level_includes_stat_growth=False,
            all_initialized_slots_restored_before_each_case=True,preflight_queries_can_populate_caches=True,
            forced_calls_bypass_failed_level_gate=True,snapshot_phases=['actual_input_after_preflight','after_native_conversion','after_graphic_queries'],
            scope='ROM initialized characters and supplied raw-level test input; original conversion and graphics selectors; UI/save/story flows not executed'),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in [(0x2A180,0x2A1B4),(0x36984,0x36994),(0x37BDC,0x37CA0),(0x2B278,0x2B370)]],
        store_sites=[dict(rom_pc=pc,instruction_bytes_hex=rom[pc:pc+4].hex(),sha256=sha(rom[pc:pc+4])) for pc in sorted(sites)],
        snapshots=dict(file='character-classes/promotion-actors.bin',size=len(snapshots),sha256=sha(snapshots),record_stride=ACTOR_SIZE*3),
        initial_slots=slots,descriptors=descriptors,write_traces=traces,promotion_cases=entries)
    data['summary']=summarize(data);(target/'promotion-actors.bin').write_bytes(snapshots);return data

def summarize(data):
    original=[e for e in data['promotion_cases'] if e['mode']=='initial_level']
    return dict(initial_slots=len(data['initial_slots']),initial_class_ids=len({s['initial_class_id'] for s in data['initial_slots']}),descriptor_candidates=len(data['descriptors']),
        promotion_cases=len(data['promotion_cases']),promotable_initial_slots=len(original),excluded_initial_slots=sum(not s['initial_descriptor_predicate'] for s in data['initial_slots']),
        original_level_gate_satisfied=sum(bool(e['predicates_before']['level']) for e in original),seeded_level_cases=sum(e['mode']=='raw_level_10' for e in data['promotion_cases']),
        map_changes=sum(e['graphics_before']['map_resource_id']!=e['graphics_after']['map_resource_id'] for e in original),
        portrait_changes=sum(e['graphics_before']['portrait_resource_id']!=e['graphics_after']['portrait_resource_id'] for e in original),
        battle_changes=sum(e['graphics_before']['battle_resource_id']!=e['graphics_after']['battle_resource_id'] for e in original),
        unique_write_traces=len(data['write_traces']),native_store_sites=len(data['store_sites']))

def validate(root,data):
    initial=read(root/'art/library/initial-characters.json');pool=read(root/'art/library/text-pool.json');classified=read(root/'art/library/original-classification.json');c=data['contract']
    if data['schema_version']!=1 or data['rom_sha256']!=initial['rom_sha256'] or data['initial_characters_sha256']!=digest(root/'art/library/initial-characters.json') or data['text_pool_sha256']!=digest(root/'art/library/text-pool.json'):raise ValueError('stale class source')
    if (c['class_table_rom_offset'],c['descriptor_stride'],c['name_base_string_id'],c['character_descriptor_offset'],c['character_size'])!=(BASE,8,NAME_BASE,0x5C,ACTOR_SIZE):raise ValueError('unsupported class contract')
    fixed=dict(native_descriptor_constructor=0x8037BE8,native_descriptor_conversion=0x8037C84,native_character_conversion=0x802B2B8,descriptor_gate=0x802B298,level_gate=0x802B2A4,
        all_initialized_slots_restored_before_each_case=True,preflight_queries_can_populate_caches=True,forced_calls_bypass_failed_level_gate=True,
        snapshot_phases=['actual_input_after_preflight','after_native_conversion','after_graphic_queries'])
    if any(c[k]!=v for k,v in fixed.items()):raise ValueError('unsupported promotion provenance')
    for key in ('table_declared_length_verified','full_promotion_ui_rules_verified','gameplay_reachability_verified','seeded_level_includes_stat_growth'):
        if c[key]:raise ValueError('unsupported promotion scope')
    if [s['slot_id'] for s in data['initial_slots']]!=list(range(33)):raise ValueError('initial class slot coverage mismatch')
    for s,e in zip(data['initial_slots'],initial['entries']):
        ident=bytes.fromhex(e['initialization_table_raw_hex'])[1]
        if s['initial_class_id']!=ident or s['initialization_class_byte']!=ident or s['initialization_table_rom_offset']!=e['initialization_table_rom_offset']:raise ValueError('initial class source mismatch')
        if s['initial_descriptor_predicate']!=int(ident<=17) or s['initial_level_predicate']!=int(s['raw_level']>9) or s['initial_graphics']!={k:e[k] for k in s['initial_graphics']}:raise ValueError('initial class predicate/graphic mismatch')
    ids={s['initial_class_id'] for s in data['initial_slots']};closure=ids|{i+18 if i<=17 else i for i in ids}
    if [d['class_id'] for d in data['descriptors']]!=sorted(closure):raise ValueError('descriptor closure mismatch')
    for d in data['descriptors']:
        ident=d['class_id'];ref=pool['entries'][NAME_BASE+ident]
        if d['rom_offset']!=BASE+ident*8 or len(bytes.fromhex(d['raw_hex']))!=8 or d['name_string_id']!=NAME_BASE+ident or d['name_rom_offset']!=ref['pointer_rom_offset'] or d['name_tokens']!=token_units(bytes.fromhex(ref['tokens_hex'])):raise ValueError('descriptor/name mismatch')
        if d['native_convertible']!=int(ident<=17) or d['converted_class_id']!=(ident+18 if ident<=17 else ident) or d['unicode_transcription'] is not None:raise ValueError('descriptor conversion/label mismatch')
    specs=[(s['slot_id'],mode) for s in data['initial_slots'] if s['initial_descriptor_predicate'] for mode in ('initial_level','raw_level_10')]
    if [(e['slot_id'],e['mode']) for e in data['promotion_cases']]!=specs:raise ValueError('promotion case coverage mismatch')
    traces={t['id']:t['writes'] for t in data['write_traces']};sites={s['rom_pc']:s for s in data['store_sites']};snapshots=bytearray();known={e['id']:e['category'] for e in classified['entries']};used=set()
    if len(traces)!=len(data['write_traces']) or len(sites)!=len(data['store_sites']):raise ValueError('duplicate promotion evidence')
    for s in sites.values():
        raw=bytes.fromhex(s['instruction_bytes_hex'])
        if len(raw)!=4 or sha(raw)!=s['sha256']:raise ValueError('invalid store instruction evidence')
    for e in data['promotion_cases']:
        slot=data['initial_slots'][e['slot_id']];before=bytes.fromhex(e['before_hex']);after=bytes.fromhex(e['after_transition_hex']);queried=bytes.fromhex(e['after_queries_hex'])
        if any(len(raw)!=ACTOR_SIZE for raw in (before,after,queried)):raise ValueError('invalid promotion actor size')
        level=slot['raw_level'] if e['mode']=='initial_level' else 10
        if word(before,0x58)!=level or e['raw_level_before']!=level or e['predicates_before']!=dict(descriptor=1,level=int(level>9)):raise ValueError('promotion level/gate mismatch')
        if e['class_before']!=slot['initial_class_id'] or e['class_after']!=e['class_before']+18 or class_id(before)!=e['class_before'] or class_id(after)!=e['class_after'] or class_id(queried)!=e['class_after']:raise ValueError('promotion class mismatch')
        if word(after,0x58)!=1 or word(after,0x108)!=1 or before[0x128:0x148]!=after[0x128:0x148]:raise ValueError('promotion level/status/name mismatch')
        for off,cap in STAT_CAPS.items():
            value=word(before,off);wanted=min(cap,value*85//100+1 if value>0 else value)
            if word(after,off)!=wanted:raise ValueError('promotion stat scaling mismatch')
        if word(after,0x60)!=word(after,0x64) or word(after,0x68)!=word(after,0x6C):raise ValueError('promotion current/max pair mismatch')
        restored=bytearray(before);used.add(e['write_trace_id'])
        for w in traces[e['write_trace_id']]:
            if w['rom_pc'] not in sites or w['size'] not in (1,2,4) or not 0<=w['offset']<=ACTOR_SIZE-w['size']:raise ValueError('invalid promotion write')
            restored[w['offset']:w['offset']+w['size']]=w['value'].to_bytes(w['size'],'little')
        if restored!=after:raise ValueError('promotion write replay mismatch')
        if e['snapshot_offset']!=len(snapshots):raise ValueError('promotion snapshot offset mismatch')
        snapshots.extend(before+after+queried)
        for graph in (e['graphics_before'],e['graphics_after']):
            record=bytes.fromhex(graph['battle_record_hex'])
            if len(record)!=72 or word(record,0)!=e['slot_id'] or word(record,4)!=e['slot_id']:raise ValueError('promotion graphic identity mismatch')
            for key,category in [('map_resource_id','map_actor'),('portrait_resource_id','portrait'),('battle_resource_id','battle_actor')]:
                if known.get(graph[key])!=category:raise ValueError('unknown promotion graphic')
        if any(e['graphics_before'][k]!=v for k,v in slot['initial_graphics'].items()):raise ValueError('pre-promotion graphic differs from original slot')
        if bytes.fromhex(e['graphics_before']['battle_record_hex'])[0x31]!=0 or bytes.fromhex(e['graphics_after']['battle_record_hex'])[0x31]!=1:raise ValueError('promotion variant flag mismatch')
    if used!=set(traces) or data['snapshots']!=dict(file='character-classes/promotion-actors.bin',size=len(snapshots),sha256=sha(snapshots),record_stride=ACTOR_SIZE*3):raise ValueError('promotion snapshot/trace coverage mismatch')
    if data['summary']!=summarize(data):raise ValueError('stale class/promotion summary')

def report(data):
    s=data['summary'];lines=['# 职业／类型描述与受控转职素材','',
        f"33 个初始化槽关联 {s['initial_class_ids']} 个职业／类型描述；沿原描述转换取得 {s['descriptor_candidates']} 个有来源的描述候选。对 {s['promotable_initial_slots']} 个槽执行两组受控输入，共 {s['promotion_cases']} 次原角色转换。",'',
        '## 来源与条件', '',
        '- 原初始化 0x0802A180 读取主表 byte 1，经 0x08037BE8 构造描述，保存到角色 +0x5C。描述表基址 ROM 0x001F2358，步长 8；名称 getter 0x08037C3C 使用字符串号 0x10BC + 描述编号。',
        '- 原 0x08037C70 检查描述编号 <=17；原 0x08037C84 对这类描述将指针 +0x90，即编号 +18。39 项是初始化描述及此转换的闭包，不宣称已确认整个表的物理长度。',
        '- 原角色检查 0x0802B298 对应描述条件，0x0802B2A4 检查 +0x58 >9。原角色转换函数为 0x0802B2B8。', '',
        f"原初始化等级下，{s['original_level_gate_satisfied']} 个可转换槽的等级检查为真；其余测试仍强制调用原转换函数，不能视为合法剧情输入。第二组只把 +0x58 写为 10，共 {s['seeded_level_cases']} 例，不包含升级成长过程。完整 UI、存档和剧情资格未执行。", '',
        '## 转换结果', '',
        f"按初始化等级组统计：地图图形变化 {s['map_changes']} 项、头像变化 {s['portrait_changes']} 项、战斗图形变化 {s['battle_changes']} 项。每项同时保留未变化的复用资源，不额外生成假变体。", '',
        '原函数将描述编号 +18、等级重置为 1、状态 +0x108 的 bit0 置位，战斗记录 +0x31 随之从 0 变 1。已核对七个数值字段的 85% 向下取整再加 1 与各字段上限，以及两个当前/最大值字段对；零值保持零。数值字段含义未统一命名，保持原偏移。', '',
        '查询会填充缓存，因此快照分三段保存：实际输入（预查询后）、原转换结束、图形查询后。原转换写入按原 PC/宽度/值保存并逐字节重放；图形查询产生的缓存写入不混入转换轨迹。', '',
        '## 编号与用途边界', '',
        '职业／类型描述、人物身份编号、图形编号、外观选择值是不同数据。早期 initial-characters.json 的 native_class_query 是原外观选择返回值，不能直接当作本表职业编号。特殊描述也保留原名称图片，不强行归入通用职业。', '',
        '原图与令牌尚未转录为 Unicode；完整包 character-classes/index.html 并排查看转职前后地图人物、头像和战斗图形，并显示条件检查及测试注入。机器数据见 [character-classes.json](character-classes.json)。', '',
        '| 初始化槽 | 初始描述 | 原等级字段 | 描述条件 | 等级条件 |','|---:|---:|---:|---:|---:|']
    lines += [f"| {r['slot_id']} | {r['initial_class_id']} | {r['raw_level']} | {r['initial_descriptor_predicate']} | {r['initial_level_predicate']} |" for r in data['initial_slots']]
    lines += ['', '后续继续查完整转职 UI 资格、可保存状态、成长变体、职业名称转录，以及攻击/受伤等动作语义。','']
    return '\n'.join(lines)

def preview(root,src,data):
    target=src/'character-classes';glyphs={g['token']:bytes.fromhex(g['raw_hex']) for g in read(root/'art/library/text-pool.json')['glyphs']};known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']};names={e['slot_id']:e for e in read(root/'art/library/character-names.json')['entries']};descriptors={d['class_id']:d for d in data['descriptors']}
    for d in data['descriptors']:
        image=Image.new('RGBA',(len(d['name_tokens'])*12,12))
        for i,t in enumerate(d['name_tokens']):image.paste(render(glyphs[t]),(i*12,0))
        image.save(src/d['name_image'])
    sections=[]
    for slot in data['initial_slots']:
        i=slot['slot_id'];rows=[e for e in data['promotion_cases'] if e['slot_id']==i];old=descriptors[slot['initial_class_id']]
        header=f'<section id="slot-{i}"><h2>槽 {i} · {html.escape(names[i]["display_transcription"])}</h2><img class="name" src="../{slot["name_image"]}"><p>初始职业／类型 {old["class_id"]} <img class="name" src="{Path(old["name_image"]).name}"> · 等级字段 {slot["raw_level"]} · 描述条件 {slot["initial_descriptor_predicate"]} · 等级条件 {slot["initial_level_predicate"]}</p>'
        if not rows:sections.append(header+'<p>描述条件未满足，本批未调用角色转换函数。</p></section>');continue
        e=rows[0];new=descriptors[e['class_after']];header+=f'<p>转换后描述 {new["class_id"]} <img class="name" src="{Path(new["name_image"]).name}">；以下素材来自原初始化等级组的受控调用。</p>'
        for key,label in [('map_resource_id','地图人物'),('portrait_resource_id','头像'),('battle_resource_id','初始战斗图形')]:
            header+='<h3>'+label+'</h3><div class="pair">'+''.join(f'<figure><img loading="lazy" src="../{known[e[phase][key]]["extraction_relative_image"]}"><figcaption>{title}<br>{e[phase][key]}</figcaption></figure>' for phase,title in [('graphics_before','转换前'),('graphics_after','转换后')])+'</div>'
        header+=''.join(f'<details><summary>{r["mode"]} · 描述/等级检查 {r["predicates_before"]["descriptor"]}/{r["predicates_before"]["level"]}</summary><pre>{html.escape(json.dumps(r,ensure_ascii=False,indent=2))}</pre></details>' for r in rows)
        sections.append(header+'</section>')
    table=''.join(f'<tr><td>{d["class_id"]}</td><td><img class="name" src="{Path(d["name_image"]).name}"></td><td>{d["name_string_id"]}</td><td>{d["converted_class_id"]}</td><td>{d["raw_hex"]}</td></tr>' for d in data['descriptors'])
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>职业与受控转职素材</title><style>body{font:16px sans-serif;padding:24px;background:#eee}img{image-rendering:pixelated;max-width:240px;max-height:200px}.name{height:36px;vertical-align:middle}.pair{display:flex;gap:24px;flex-wrap:wrap}section{border-bottom:1px solid #aaa;padding:20px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}td{padding:8px}</style><h1>职业与受控转职素材</h1><p><a href="../index.html">返回素材库</a> · <a href="../CHARACTER-CLASSES.md">来源与边界</a> · <a href="promotion-actors.bin">角色三阶段快照</a></p><p>受控执行原转换与原图形选择器。原初始化等级组可能不满足等级条件；raw_level_10 组只改等级字段，不含成长过程。两组都未执行完整 UI/剧情资格。原图使用诊断色板。</p>'+''.join(sections)+'<h2>描述转换闭包</h2><table><tr><th>描述</th><th>原名称字形</th><th>字符串号</th><th>原转换结果</th><th>原 8 字节</th></tr>'+table+'</table></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/character-classes.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('CHARACTER-CLASSES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale class report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('CHARACTER-CLASSES.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('CHARACTER_CLASSES: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
