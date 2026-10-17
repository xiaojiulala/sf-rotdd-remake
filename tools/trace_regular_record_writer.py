#!/usr/bin/env python3
"""Document the native ordinary-battle record writer using controlled interfaces."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
from itertools import product
try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe

STATS={2:0x123,3:0x12345,4:0x23456,5:0x34567,6:0x45678}
FIELDS=[
 (0,4,'interface_id','character interface virtual +0x0C',[0x3021C]),
 (4,4,'graphic_id','map entity byte +4 via 0x08027E78',[0x30224]),
 (8,4,'lookup_b','0x0802F6B8; written only when entity virtual +0x20 returns zero',[0x30294]),
 (12,4,'lookup_a','0x0802F658',[0x30264]),
 (20,4,'interface_value_24','character interface virtual +0x24',[0x302F6]),
 (32,4,'item_value','0x08029738 -> 0x08037484; subtype 5 overwrites with zero',[0x30242,0x3033C]),
 (36,2,'stat_selector_3','character virtual +0x40 with selector 3',[0x302B8]),
 (38,2,'stat_selector_4','character virtual +0x40 with selector 4',[0x302C8]),
 (40,2,'stat_selector_5','character virtual +0x40 with selector 5',[0x302D8]),
 (42,2,'stat_selector_6','character virtual +0x40 with selector 6',[0x302E8]),
 (44,1,'stat_selector_2','character virtual +0x40 with selector 2',[0x302A8]),
 (45,1,'aux_sprite_selector','status flags 3/4/6/7, priority in 0x08030354; consumed by 0x08065678',[0x303B4]),
 (49,1,'variant_flag','character +0x104 flag selector 0, via native 0x0802C608',[0x30236]),
 (54,1,'status_category_nonzero','native 0x0802CED0 category result',[0x303C6,0x303D8]),
 (56,4,'reset_field_38','literal zero',[0x302FA]),
 (60,4,'subtype_override','character virtual +0x10: subtype 3/4/6/5 -> 11/12/13/31',[0x30338,0x30342]),
]


def probe_writer(rom):
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
    p=LoaderProbe(rom);actor=0x2004000;node=0x2006000;entity=0x2008000;char=0x200A000;context=0x2010000;dest=context+12
    p.cpu.mem_write(actor,struct.pack('<I',0x200D000))
    p.cpu.mem_write(node+8,struct.pack('<I',0x200C000));p.cpu.mem_write(0x200C014,struct.pack('<I',0x2020001))
    p.cpu.mem_write(entity+0x10,struct.pack('<I',0x200C100))
    for off,ptr in [(0x18,0x2020011),(0x20,0x2020021)]:p.cpu.mem_write(0x200C100+off,struct.pack('<I',ptr))
    p.cpu.mem_write(char+0x10C,struct.pack('<I',0x200C200))
    for off,ptr in [(0xC,0x2020031),(0x10,0x2020041),(0x24,0x2020051),(0x40,0x2020061)]:p.cpu.mem_write(0x200C200+off,struct.pack('<I',ptr))
    p.cpu.mem_write(char+0xBC,struct.pack('<I',0x200E000));p.cpu.mem_write(0x200E00A,b'\x56')
    current={};writes=[]
    def hook(cpu,address,size,unused):
        values={0x2020000:entity,0x2020010:char,0x2020020:current['entity_predicate'],
            0x2020030:current['interface_id'],0x2020040:current['subtype'],0x2020050:0x10203040,
            0x8028518:3,0x802853C:5,0x802F658:0x1111,0x802F6B8:0x2222}
        value=STATS[cpu.reg_read(p.regs[1])] if address==0x2020060 else values[address]
        cpu.reg_write(p.regs[0],value);cpu.reg_write(p.pc,cpu.reg_read(p.lr))
    for address in (0x2020000,0x2020010,0x2020020,0x2020030,0x2020040,0x2020050,0x2020060,
                    0x8028518,0x802853C,0x802F658,0x802F6B8):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
    p.call(0x8071198,[context]);template=bytes(p.cpu.mem_read(dest,72))
    def memory(cpu,access,address,size,value,unused):
        writes.append(dict(offset=address-dest,size=size,writer_rom_offset=cpu.reg_read(p.pc)-0x8000000))
    p.cpu.hook_add(UC_HOOK_MEM_WRITE,memory,begin=dest,end=dest+71)
    outputs={};traces={};cases=[]
    scenarios=[(7,22,subtype,mask,predicate) for subtype,mask,predicate in product(range(8),range(256),[0,1])]
    scenarios += [(97,0,0,0,0),(22,77,0,0,0)]
    for identity,graphic,subtype,mask,predicate in scenarios:
        current=dict(interface_id=identity,graphic_id=graphic,subtype=subtype,status_mask=mask,entity_predicate=predicate)
        # Restore the original constructor's template, not a fabricated zero record.
        p.cpu.mem_write(dest,template);p.cpu.mem_write(entity+4,bytes([graphic]));p.cpu.mem_write(char+0x108,bytes([mask]));writes=[]
        for reg,value in zip(p.regs,(actor,dest,node,0)):p.cpu.reg_write(reg,value)
        p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
        p.cpu.emu_start(0x80301E1,0x3000000,count=4000)
        if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError('native ordinary-battle writer did not return')
        raw=bytes(p.cpu.mem_read(dest,72));key=raw.hex();trace=json.dumps(writes,sort_keys=True)
        if key not in outputs:outputs[key]=dict(id=f'record.{len(outputs):03d}',raw_hex=key,
            fields={name:int.from_bytes(raw[off:off+size],'little') for off,size,name,source,pcs in FIELDS})
        if trace not in traces:traces[trace]=dict(id=f'trace.{len(traces):03d}',writes=writes.copy())
        cases.append(dict(**current,record_id=outputs[key]['id'],write_trace_id=traces[trace]['id']))
    return template,list(outputs.values()),list(traces.values()),cases


def build(root,rom):
    classified=read(root/'art/library/original-classification.json')
    if hashlib.sha256(rom).hexdigest()!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    template,records,traces,cases=probe_writer(rom)
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],classification_sha256=digest(root/'art/library/original-classification.json'),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in [(0x3018C,0x303E0),(0x27E78,0x27E80),(0x2C608,0x2C7B0)]],
        layout=dict(size=72,constructor_template_hex=template.hex(),fields=[dict(offset=o,size=n,name=name,source=source,writer_rom_offsets=pcs) for o,n,name,source,pcs in FIELDS],
            untouched_bytes='inherit constructor/previous record; writer alone does not initialize all 72 bytes'),
        contract=dict(native_writer=0x80301E0,paired_writer=0x803018C,record_stride=72,
            pair_destinations='context +0x0C + index*72 and context +0xE4 + index*72',
            virtual_interfaces_controlled=True,real_character_state_loaded=False,whole_regular_battle_pipeline_verified=False,
            names_verified=False,stat_names_verified=False,interface_id_equals_graphic_id_required=False,
            native_status_getters_executed=True,native_equipment_getter_executed=True,
            status_mask_source='character +0x108, interpreted through original getters',
            stat_getter_returns={str(k):v for k,v in STATS.items()},
            controlled_boundaries=['node/entity/character virtual returns','map coordinates','map lookup functions'],
            tagged_values_are_real_game_data=False),
        summary=dict(native_writer_cases=len(cases),unique_output_records=len(records),unique_write_traces=len(traces),documented_fields=len(FIELDS)),
        output_records=records,write_traces=traces,cases=cases)


def validate(root,data):
    classified=read(root/'art/library/original-classification.json')
    if data['schema_version']!=1 or data['rom_sha256']!=classified['rom_sha256'] or data['classification_sha256']!=digest(root/'art/library/original-classification.json'):raise ValueError('stale ROM/classification')
    if data['layout']['fields']!=[dict(offset=o,size=n,name=name,source=source,writer_rom_offsets=pcs) for o,n,name,source,pcs in FIELDS]:raise ValueError('field layout mismatch')
    template=bytes.fromhex(data['layout']['constructor_template_hex']);records={r['id']:r for r in data['output_records']};traces={r['id']:r for r in data['write_traces']}
    if len(template)!=72 or len(records)!=len(data['output_records']) or len(traces)!=len(data['write_traces']):raise ValueError('invalid normalized records')
    expected={(7,22,s,m,p) for s,m,p in product(range(8),range(256),[0,1])}|{(97,0,0,0,0),(22,77,0,0,0)}
    keys=[tuple(c[k] for k in ('interface_id','graphic_id','subtype','status_mask','entity_predicate')) for c in data['cases']]
    if set(keys)!=expected or len(keys)!=len(expected):raise ValueError('writer input coverage mismatch')
    for r in records.values():
        raw=bytes.fromhex(r['raw_hex'])
        if len(raw)!=72 or r['fields']!={name:int.from_bytes(raw[o:o+n],'little') for o,n,name,source,pcs in FIELDS}:raise ValueError('invalid typed fields')
    valid_writes={(o,n,pc) for o,n,name,source,pcs in FIELDS for pc in pcs}
    for case in data['cases']:
        record=records[case['record_id']];raw=bytes.fromhex(record['raw_hex']);f=record['fields'];mask=case['status_mask'];subtype=case['subtype']
        if f['interface_id']!=case['interface_id'] or f['graphic_id']!=case['graphic_id'] or f['variant_flag']!=mask&1:raise ValueError('identity or variant field mismatch')
        if f['subtype_override']!={3:11,4:12,6:13,5:31}.get(subtype,0) or f['item_value']!=(0 if subtype==5 else 0x56):raise ValueError('subtype branch mismatch')
        if f['aux_sprite_selector']!=next((value for bit,value in [(3,2),(4,4),(6,3),(7,5)] if mask&(1<<bit)),template[45]):raise ValueError('status priority mismatch')
        if f['status_category_nonzero']!=int(bool(mask&0xBA)):raise ValueError('status category mismatch')
        if f['lookup_a']!=0x1111 or f['lookup_b']!=(0x2222 if not case['entity_predicate'] else int.from_bytes(template[8:12],'little')):raise ValueError('conditional lookup mismatch')
        for selector,offset,size in [(2,44,1),(3,36,2),(4,38,2),(5,40,2),(6,42,2)]:
            if int.from_bytes(raw[offset:offset+size],'little')!=STATS[selector]&((1<<(8*size))-1):raise ValueError('native store width mismatch')
        written=set()
        for w in traces[case['write_trace_id']]['writes']:
            if (w['offset'],w['size'],w['writer_rom_offset']) not in valid_writes:raise ValueError('unknown record store')
            written.update(range(w['offset'],w['offset']+w['size']))
        if any(raw[i]!=template[i] for i in range(72) if i not in written):raise ValueError('unwritten constructor byte changed')
    for field in ('real_character_state_loaded','whole_regular_battle_pipeline_verified','names_verified','stat_names_verified','interface_id_equals_graphic_id_required','tagged_values_are_real_game_data'):
        if data['contract'][field]:raise ValueError('unsupported identity or runtime claim')
    if data['summary']!=dict(native_writer_cases=len(keys),unique_output_records=len(records),unique_write_traces=len(traces),documented_fields=len(FIELDS)):raise ValueError('stale summary')


def report(data):
    s=data['summary'];lines=['# 常规战斗角色记录写入结构','',
        f"找到原单条写入函数 0x080301E0 与成对写入入口 0x0803018C。单条函数完成 {s['native_writer_cases']} 次隔离执行，整理 {s['documented_fields']} 个写入字段、{s['unique_write_traces']} 种写入路径。",'',
        '## 关键结论','',
        '- 记录 +0x00 来自角色接口虚方法 +0x0C；+0x04 来自地图实体对象的字节 +4。来源不同，不能要求两个编号相等。',
        '- 原成对入口按 72 字节步长写入上下文 +0x0C 与 +0xE4 两个区域，本轮尚未完整执行其调用链。',
        '- 记录 +0x31 来自角色状态选择器 0；原状态读取函数和辅助状态函数实际执行，未直接伪造其返回值。',
        '- 角色虚方法 +0x10 返回 3/4/6/5 时，+0x3C 分别写 11/12/13/31；返回 5 还会把 +0x20 清零。其他测试值写零。',
        '- 辅助图形选择值 +0x2D 按状态位 3、4、6、7 的先后次序分别写 2、4、3、5，同时命中时按原优先级保留。',
        '- 写入函数不负责填满全部 72 字节；未写字段沿用原构造器或上一状态，不能将它当作独立零初始化器。','',
        '## 字段来源','', '| 偏移 | 字节数 | 技术字段 | 原来源 |','|---|---:|---|---|']
    lines += [f"| 0x{f['offset']:02X} | {f['size']} | {f['name']} | {f['source']} |" for f in data['layout']['fields']]
    lines += ['', '## 验证范围','',
        '状态字节全部 256 种、子类型 0–7、实体条件 0/1，共 4096 组；另加两个不同身份/图形编号输入。角色接口、地图坐标和地形查询使用受控替身，使用超出字节/半字范围的数值核对原写入宽度。装备选择和状态解码执行原代码。', '',
        '这些输入是测试数据，不是存档或真实实战数据。尚未取得常规战斗的真实角色实例，未验证整条常规战斗生成流水线；人物姓名、数值含义与状态名称也未据此猜测。', '',
        '机器结构见 [regular-record-writer.json](regular-record-writer.json)。完整整理包内打开 regular-record-writer/index.html 可检查原始字节、字段和值的来源。','']
    return '\n'.join(lines)


def preview(src,data):
    target=src/'regular-record-writer';target.mkdir(parents=True,exist_ok=True)
    fields=''.join(f'<tr><td>{f["offset"]:02X}</td><td>{f["size"]}</td><td>{f["name"]}</td><td>{f["source"]}</td></tr>' for f in data['layout']['fields'])
    cases=''.join(f'<tr><td>{c["interface_id"]} / {c["graphic_id"]} / {c["subtype"]} / {c["status_mask"]:02X} / {c["entity_predicate"]}</td><td>{c["record_id"]}</td><td>{c["write_trace_id"]}</td></tr>' for c in data['cases'])
    outputs=''.join(f'<details><summary>{r["id"]}</summary><pre>{json.dumps(r,ensure_ascii=False,indent=2)}</pre></details>' for r in data['output_records'])
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>常规战斗记录写入结构</title><style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}td{padding:6px;border-bottom:1px solid #555}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>常规战斗记录写入结构</h1><p><a href="../index.html">返回素材库</a> · <a href="../REGULAR-RECORD-WRITER.md">来源与验证范围</a></p><p>执行原写入代码，角色和地图接口使用受控替身；尚未取得真实实战数据。</p><table>'''+fields+'</table><details><summary>展开受控输入矩阵：身份编号 / 图形编号 / 子类型 / 状态字节 / 实体条件</summary><table>'+cases+'</table></details><h2>去重后的原写入结果</h2>'+outputs+'</html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/regular-record-writer.json'
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes());validate(root,data);text=report(data)
    if args.check:
        if path.with_name('REGULAR-RECORD-WRITER.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('REGULAR-RECORD-WRITER.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('REGULAR_RECORD_WRITER: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
