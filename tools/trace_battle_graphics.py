#!/usr/bin/env python3
"""Trace native battle selection and the shared selector-70 predicate."""
import argparse
from collections import Counter
import hashlib
import html
from itertools import product
import json
from pathlib import Path
import struct

try:
    from .catalog_people_ui import read, digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read, digest
    from investigate_original_gaps import LoaderProbe

BATTLE_IDS=list(range(33))+[97]
ARG5_VALUES=[0,11,12,13,31]
REJECTED_IDS=[33,96,98,0xFFFFFFFF]
TABLE_START=0x7ABF4
TABLE_END=0x7AE18


def probe_battles(rom, known):
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ
    probe=LoaderProbe(rom);current={}
    def code(cpu,address,size,unused):
        if address==0x8071668:
            cpu.reg_write(probe.regs[0],current['predicate_71668'])
        elif address in (0x8000440,0x801829C):
            cpu.reg_write(probe.regs[0],0x200A000)
        elif address==0x801868C:
            offset=cpu.reg_read(probe.regs[1])-0x8000000
            if offset not in known:raise ValueError('unknown battle load')
            current.update(status='sprite_load_captured',resource_id=known[offset]['id'])
            cpu.reg_write(probe.pc,0x3000000);return
        elif address==0x806554A:
            current['status']='no_sprite_load'
            cpu.reg_write(probe.pc,0x3000000);return
        cpu.reg_write(probe.pc,cpu.reg_read(probe.lr))
    def memory(cpu,access,address,size,value,unused):
        if size!=4:raise ValueError('unexpected table read size')
        current['table_reads'].append(dict(word_rom_offset=address-0x8000000,
            pointer=struct.unpack('<I',cpu.mem_read(address,4))[0]))
    for address in (0x8071668,0x8000440,0x801829C,0x801868C,0x806554A):
        probe.cpu.hook_add(UC_HOOK_CODE,code,begin=address,end=address)
    probe.cpu.hook_add(UC_HOOK_MEM_READ,memory,begin=0x8000000+TABLE_START,end=0x8000000+TABLE_END-1)
    cases=[]
    scenarios=list(product(BATTLE_IDS,[0,1],ARG5_VALUES,[0,1],[0,3]))
    scenarios += [(ident,0,0,0,0) for ident in REJECTED_IDS]
    for ident,flag,arg5,predicate,field in scenarios:
        current=dict(selector_id=ident,arg3_flag=flag,arg5=arg5,predicate_71668=predicate,
                     object_cf0=field,table_reads=[],official_name=None)
        probe.cpu.mem_write(0x2004000,bytes(0x1000))
        probe.cpu.mem_write(0x2004CF0,struct.pack('<I',field))
        # Fifth C argument is read at caller SP; native prologue adds 20 bytes.
        probe.cpu.mem_write(0x3007000,struct.pack('<I',arg5))
        for reg,value in zip(probe.regs,(0x2004000,ident,0,flag)):probe.cpu.reg_write(reg,value)
        probe.cpu.reg_write(probe.sp,0x3007000);probe.cpu.reg_write(probe.lr,0x3000001)
        probe.cpu.emu_start(0x8065465,0x3000000,count=2000)
        if probe.cpu.reg_read(probe.pc)!=0x3000000 or 'status' not in current:
            raise ValueError(f'battle selection did not finish: {current}')
        cases.append(current)
    return cases


def probe_shared_predicate(rom,known):
    from unicorn import UC_HOOK_CODE
    probe=LoaderProbe(rom);current={};calls=0
    def code(cpu,address,size,unused):
        nonlocal calls
        if address==0x803577C:cpu.reg_write(probe.regs[0],0x2008000)
        elif address==0x8073D2C:cpu.reg_write(probe.regs[0],current['getter_return'])
        elif address in (0x8000440,0x801829C):cpu.reg_write(probe.regs[0],0x200A000)
        elif address==0x800B144:
            cpu.reg_write(probe.regs[0],0x2008000)
        elif address==0x8073D28:
            calls+=1
            if calls==1:cpu.reg_write(probe.regs[0],0x200B000)
            elif calls==2:cpu.reg_write(probe.regs[0],current['predicate_return'])
            else:raise ValueError('unexpected extra virtual call')
        elif address==0x801868C:
            offset=cpu.reg_read(probe.regs[1])-0x8000000
            if offset not in known or calls!=2:raise ValueError('invalid shared predicate capture')
            current['resource_id']=known[offset]['id']
            current['virtual_call_count']=calls
            cpu.reg_write(probe.pc,0x3000000);return
        cpu.reg_write(probe.pc,cpu.reg_read(probe.lr))
    for address in (0x803577C,0x8073D2C,0x8000440,0x801829C,0x800B144,0x8073D28,0x801868C):
        probe.cpu.hook_add(UC_HOOK_CODE,code,begin=address,end=address)
    probe.cpu.mem_write(0x2008000,struct.pack('<I',0x2009000))
    probe.cpu.mem_write(0x200B000,struct.pack('<I',0x200C000))
    cases=[]
    for kind,entry,values in [('map',0x8003E40,range(6)),('portrait',0x8019AD4,range(2))]:
        # Native lsls r0,#16 tests the low 16 bits, not the full return value.
        for getter,predicate in product(values,[0,1,0xFFFF,0x10000]):
            current=dict(kind=kind,selector_id=70,getter_return=getter,predicate_return=predicate,
                         low16_nonzero=bool(predicate&0xFFFF),official_name=None)
            calls=0
            probe.cpu.mem_write(0x2004000,bytes(0x200))
            probe.cpu.mem_write(0x20040BC,b'\xff'*4)
            for reg,value in zip(probe.regs,(0x2004000,70,0,0)):probe.cpu.reg_write(reg,value)
            probe.cpu.reg_write(probe.sp,0x3007000);probe.cpu.reg_write(probe.lr,0x3000001)
            probe.cpu.emu_start(entry|1,0x3000000,count=2000)
            if probe.cpu.reg_read(probe.pc)!=0x3000000 or 'resource_id' not in current:
                raise ValueError('shared predicate did not finish')
            cases.append(current)
    return cases


def build(root,rom):
    classified=read(root/'art/library/original-classification.json')
    if hashlib.sha256(rom).hexdigest()!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    known={e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'}
    all_battle=probe_battles(rom,known);shared=probe_shared_predicate(rom,known)
    battle=[r for r in all_battle if r['selector_id'] in BATTLE_IDS]
    rejected=[r for r in all_battle if r['selector_id'] in REJECTED_IDS]
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],
        classification_sha256=digest(root/'art/library/original-classification.json'),
        people_ui_sha256=digest(root/'art/library/people-ui.json'),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest())
                            for a,b in [(0x65464,0x6555C),(0x4D1C,0x4D60),(0x19F64,0x19F98)]],
        contract=dict(battle_entry=0x8065464,battle_ids=BATTLE_IDS,arg3_flags=[0,1],arg5_values=ARG5_VALUES,
            predicate_71668_values=[0,1],object_cf0_values=[0,3],
            stubbed_services=['allocation','sprite_init','0x08071668 predicate return'],
            real_predicate_717e4_executed=True,real_release_65e20_executed=True,
            runtime_state_meaning_verified=False,character_identity_verified=False,
            shared_predicate_chain=['0x0800B144','vtable +0x40','vtable +0x8C'],
            shared_predicate_runtime_meaning=None,shared_predicate_tests=[0,1,65535,65536]),
        summary=dict(battle_cases=len(battle),rejected_id_cases=len(rejected),battle_distinct_resources=len({r['resource_id'] for r in battle if 'resource_id' in r}),
            battle_table_words_read=len({v['word_rom_offset'] for r in battle for v in r['table_reads']}),
            shared_predicate_cases=len(shared),shared_predicate_resources=len({r['resource_id'] for r in shared})),
        battle_cases=battle,rejected_id_cases=rejected,shared_predicate_cases=shared)


def validate(root,data):
    classified=read(root/'art/library/original-classification.json')
    if data['schema_version']!=1 or data['rom_sha256']!=classified['rom_sha256']:raise ValueError('ROM/schema mismatch')
    for field,name in [('classification_sha256','original-classification.json'),('people_ui_sha256','people-ui.json')]:
        if data[field]!=digest(root/'art/library'/name):raise ValueError('stale source reference')
    known={e['id']:e for e in classified['entries'] if e['kind']=='sprite'}
    expected=set(product(BATTLE_IDS,[0,1],ARG5_VALUES,[0,1],[0,3]))
    keys=[(r['selector_id'],r['arg3_flag'],r['arg5'],r['predicate_71668'],r['object_cf0']) for r in data['battle_cases']]
    if set(keys)!=expected or len(keys)!=len(expected):raise ValueError('battle matrix mismatch')
    for r in data['battle_cases']:
        if r['official_name'] is not None:raise ValueError('unproven identity')
        if r['status']!='sprite_load_captured' or known.get(r.get('resource_id'),{}).get('category')!='battle_actor':
            raise ValueError('unknown battle resource')
        if not r['table_reads']:raise ValueError('missing native table read evidence')
        for ref in r['table_reads']:
            if not TABLE_START<=ref['word_rom_offset']<TABLE_END or ref['word_rom_offset']%4:
                raise ValueError('invalid table read')
        if r['table_reads'][-1]['pointer']!=known[r['resource_id']]['rom_offset']+0x8000000:
            raise ValueError('selected sprite differs from final native table read')
    rejected=data['rejected_id_cases']
    if [r['selector_id'] for r in rejected]!=REJECTED_IDS or any(r['status']!='no_sprite_load' or r['table_reads'] or 'resource_id' in r for r in rejected):
        raise ValueError('invalid rejected-ID evidence')
    expected={(kind,g,p) for kind,values in [('map',range(6)),('portrait',range(2))] for g,p in product(values,[0,1,65535,65536])}
    actual=[(r['kind'],r['getter_return'],r['predicate_return']) for r in data['shared_predicate_cases']]
    if set(actual)!=expected or len(actual)!=len(expected):raise ValueError('shared predicate matrix mismatch')
    for r in data['shared_predicate_cases']:
        if r['selector_id']!=70 or r['virtual_call_count']!=2 or r['low16_nonzero']!=bool(r['predicate_return']&65535):
            raise ValueError('invalid shared predicate evidence')
        if r['resource_id'] not in known or r['official_name'] is not None:raise ValueError('unproven shared identity')
    if data['contract']['runtime_state_meaning_verified'] or data['contract']['character_identity_verified']:
        raise ValueError('unsupported runtime or identity claim')
    expected_summary=dict(battle_cases=len(keys),rejected_id_cases=len(rejected),battle_distinct_resources=len({r['resource_id'] for r in data['battle_cases']}),
        battle_table_words_read=len({v['word_rom_offset'] for r in data['battle_cases'] for v in r['table_reads']}),
        shared_predicate_cases=len(actual),shared_predicate_resources=len({r['resource_id'] for r in data['shared_predicate_cases']}))
    if data['summary']!=expected_summary:raise ValueError('stale summary')


def report(data):
    s=data['summary'];lines=['# 战斗图形加载与编号 70 条件分支','',
        f"原生战斗加载器 `0x08065464` 已隔离执行 {s['battle_cases']} 个用例，捕获 {s['battle_distinct_resources']} 个不同图形资源，实际读取 {s['battle_table_words_read']} 个表槽。",'',
        '这是原加载代码对输入值的选择结果，未确认输入状态的剧情含义、角色姓名或动作语义。没有把战斗编号与地图编号按数字自动配对。','',
        '## 已确认的选择规则','',
        '- 原生 `0x080717E4` 判定本入口接受 0–32 与 97；测试矩阵包含这 34 个编号，另验证 33、96、98、0xFFFFFFFF 均提前返回且不读取图形表。其他战斗入口仍待查。',
        '- 常规分支从 `0x0007ABF4` 或 `0x0007AC78` 按编号取指针；选表受第 4 参数的低字节及 `0x08071668` 返回值影响。',
        '- 第 5 参数为 31 时，以及编号 12/第 5 参数 11、编号 30/参数 11、编号 15/参数 13、编号 10/参数 12 时，会读取 `0x0007ACFC` 起的专用槽。',
        '- 编号 6、第 4 参数低字节为零、对象 +0xCF0 为 3 时存在额外替换；前面的条件具有优先级，逐项以机器数据为准。',
        '- 空指针会回退到 `0x0007ABF4` 的首项，不能删除原空槽后重新编号。','',
        '第 5 参数测试值为 0、11、12、13、31；对象 +0xCF0 测试 0/3；第 4 参数测试 0/1；`0x08071668` 条件返回值测试 0/1。未把这些值命名为职业、武器或剧情开关。','',
        '## 编号 70 的共享条件','',
        '地图和头像分支均执行 `0x0800B144 → 虚表 +0x40 → 返回对象的虚表 +0x8C`。最终条件只检查返回值低 16 位是否非零，故 65536 和 0 选择同一分支。','',
        f"已记录 {s['shared_predicate_cases']} 个用例、{s['shared_predicate_resources']} 个不同图形资源。两种选择器共享这条条件链，但角色正式姓名和条件在实际剧情中的意义仍未确定。",'',
        '| 选择器 | 低 16 位非零 | 原始资源 |','|---|---|---|']
    pairs=sorted({(r['kind'],r['low16_nonzero'],r['resource_id']) for r in data['shared_predicate_cases']})
    lines += [f'| {kind} | {flag} | {resource} |' for kind,flag,resource in pairs]
    lines += ['','## 下一批缺口','',
        '第二战斗入口与动作请求已继续核对，见 [后续整理](BATTLE-ACTIONS.md)。仍需追踪调用者与角色数据，将编号、姓名、地图形象、头像、战斗形象关联到同一条原始记录；动作含义、字体、物品名称、音频和地图通行边界尚需整理。','',
        '机器证据见 [battle-graphics.json](battle-graphics.json)。完整整理包内打开 battle-graphics/index.html 可查看图形与每条选表证据。','']
    return '\n'.join(lines)


def preview(root,src,data):
    target=src/'battle-graphics';target.mkdir(parents=True,exist_ok=True)
    known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']}
    def image(resource):
        return f'<img loading="lazy" src="../{known[resource]["extraction_relative_image"]}">{resource}'
    rows=[]
    for r in data['battle_cases']:
        state=' / '.join(str(r[k]) for k in ('selector_id','arg3_flag','arg5','predicate_71668','object_cf0'))
        refs=' → '.join(f'{v["word_rom_offset"]:08X}' for v in r['table_reads'])
        rows.append(f'<tr><td>{state}</td><td>{refs}</td><td>{image(r["resource_id"])}</td></tr>')
    shared=''.join(f'<tr><td>{kind}</td><td>{flag}</td><td>{image(resource)}</td></tr>'
        for kind,flag,resource in sorted({(r['kind'],r['low16_nonzero'],r['resource_id']) for r in data['shared_predicate_cases']}))
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>战斗图形加载核对</title>
<style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}td{padding:8px;border-bottom:1px solid #555}img{image-rendering:pixelated;max-width:160px;max-height:140px;vertical-align:middle;margin-right:12px}</style>
<h1>战斗图形加载核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../BATTLE-GRAPHICS.md">选择规则及证据范围</a></p>
<p>原生选择结果不等于人物身份已确认。条件名、角色姓名和动作含义仍待核对。</p><h2>编号 70 共享条件的两侧原图</h2>
<table><tr><th>选择器</th><th>低16位非零</th><th>原图</th></tr>'''+shared+'''</table><details><summary>展开全部战斗加载用例</summary><p>输入依次为：编号 / 第4参数 / 第5参数 / 71668条件返回值 / 对象CF0字段</p><table><tr><th>输入</th><th>实际读取表槽</th><th>原图</th></tr>'''+''.join(rows)+'</table></details></html>'
    (target/'index.html').write_text(page,encoding='utf-8')
    (target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/battle-graphics.json'
    if args.check and (args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes());validate(root,data);text=report(data)
    if args.check:
        if path.with_name('BATTLE-GRAPHICS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        path.with_name('BATTLE-GRAPHICS.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('BATTLE_GRAPHICS: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
