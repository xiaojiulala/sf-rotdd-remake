#!/usr/bin/env python3
"""Trace the second battle loader and native animation request routing."""
import argparse
import hashlib
from itertools import product
import json
from pathlib import Path
import struct

try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe

ENEMY_IDS=list(range(33,97))
REJECTED_IDS=[0,32,97,0xFFFFFFFF]
STYLE_ROWS=29
ACTION_BASE=0x7AEB8


def probe_second_loader(rom,known):
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
    p=LoaderProbe(rom);current={}
    def hook(cpu,address,size,unused):
        if address in (0x8000440,0x801829C):cpu.reg_write(p.regs[0],0x200A000)
        elif address==0x801868C:
            offset=cpu.reg_read(p.regs[1])-0x8000000
            if offset not in known:raise ValueError('unknown second-loader resource')
            current.update(resource_id=known[offset]['id'],sprite_channel=cpu.reg_read(p.regs[2]),status='sprite_load_captured')
            cpu.reg_write(p.pc,0x3000000);return
        elif address==0x80655B0:
            current['status']='no_sprite_load';cpu.reg_write(p.pc,0x3000000);return
        cpu.reg_write(p.pc,cpu.reg_read(p.lr))
    def memory(cpu,access,address,size,value,unused):
        current['table_reads'].append(dict(word_rom_offset=address-0x8000000,pointer=struct.unpack('<I',cpu.mem_read(address,4))[0]))
    for address in (0x8000440,0x801829C,0x801868C,0x80655B0):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
    p.cpu.hook_add(UC_HOOK_MEM_READ,memory,begin=0x807AD18,end=0x807AE17)
    cases=[]
    for ident in ENEMY_IDS+REJECTED_IDS:
        current=dict(selector_id=ident,table_reads=[],official_name=None)
        p.cpu.mem_write(0x2004000,bytes(0x1000))
        for reg,value in zip(p.regs,(0x2004000,ident,0,0)):p.cpu.reg_write(reg,value)
        p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
        p.cpu.emu_start(0x806555D,0x3000000,count=2000)
        if p.cpu.reg_read(p.pc)!=0x3000000 or 'status' not in current:raise ValueError('second loader did not finish')
        cases.append(current)
    return cases


def probe_actions(rom):
    from unicorn import UC_HOOK_CODE
    p=LoaderProbe(rom);current={}
    def hook(cpu,address,size,unused):
        if address==0x807155C:cpu.reg_write(p.regs[0],current['predicate_7155c'])
        elif address==0x80184D4:
            current['animation_calls'].append(dict(sprite_pointer=cpu.reg_read(p.regs[0]),
                playback_arg=cpu.reg_read(p.regs[1]),group_index=cpu.reg_read(p.regs[2]),
                frame_arg=cpu.reg_read(p.regs[3])))
        cpu.reg_write(p.pc,cpu.reg_read(p.lr))
    for address in (0x807155C,0x80184D4):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
    rows=[]
    for row in range(STYLE_ROWS):
        groups=[]
        for request in range(5):
            p.call(0x806F010,[0,row,request]);value=p.cpu.reg_read(p.regs[0])
            groups.append(value if value<0x80000000 else value-0x100000000)
        p.call(0x806F038,[0,row]);count=p.cpu.reg_read(p.regs[0])
        expected=list(struct.unpack_from('<5h',rom,ACTION_BASE+row*16))
        scan=0
        while struct.unpack_from('<h',rom,ACTION_BASE+row*16+scan*2)[0]!=-1:
            scan+=1
            if scan>128:raise ValueError('unbounded count scan')
        if groups!=expected or count!=scan:
            raise ValueError(f'native action table/count mismatch row={row} groups={groups} expected={expected} count={count}')
        rows.append(dict(style_row=row,rom_offset=ACTION_BASE+row*16,groups=groups,
            native_count=count,count_crosses_row=bool(count>=8),extra_bytes_hex=rom[ACTION_BASE+row*16+10:ACTION_BASE+(row+1)*16].hex(),meaning=None))
    cases=[]
    for style,channel,request,predicate in product(range(STYLE_ROWS),range(5),range(5),[0,1]):
        current=dict(style_row=style,channel=channel,action_request=request,predicate_7155c=predicate,animation_calls=[])
        p.cpu.mem_write(0x2004000,bytes(0x1000))
        for slot in range(5):p.cpu.mem_write(0x2004CC4+slot*4,struct.pack('<I',0x200A000+slot*0x100))
        p.cpu.mem_write(0x2004CF6,bytes([style,style]))
        for reg,value in zip(p.regs,(0x2004000,channel,0,request)):p.cpu.reg_write(reg,value)
        p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
        p.cpu.emu_start(0x8065779,0x3000000,count=2000)
        if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError(f'wrapper did not return {current}, pc={p.cpu.reg_read(p.pc):08X}')
        current['native_return']=p.cpu.reg_read(p.regs[0]);cases.append(current)
    return rows,cases


def build(root,rom):
    classified=read(root/'art/library/original-classification.json')
    if hashlib.sha256(rom).hexdigest()!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    known={e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'}
    second=probe_second_loader(rom,known);rows,actions=probe_actions(rom)
    old=read(root/'art/library/battle-graphics.json')
    selected={r['resource_id'] for r in second if 'resource_id' in r}
    previous={r['resource_id'] for r in old['battle_cases']}
    all_battle={e['id'] for e in known.values() if e['category']=='battle_actor'}
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],
        classification_sha256=digest(root/'art/library/original-classification.json'),
        battle_graphics_sha256=digest(root/'art/library/battle-graphics.json'),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in
            [(0x6555C,0x655BC),(0x65778,0x65894),(0x6F010,0x6F038),(0x6F038,0x6F070)]],
        contract=dict(second_loader=0x806555C,table_base=0x7AD18,sprite_channel=1,
            accepted_ids=ENEMY_IDS,rejected_test_ids=REJECTED_IDS,
            action_getter=0x806F010,count_getter=0x806F038,action_wrapper=0x8065778,
            sampled_style_rows=list(range(STYLE_ROWS)),row_stride=16,group_fields=5,
            style_table_boundary_exhaustive=False,action_semantics_verified=False,
            character_identity_verified=False,resource_style_pairing_verified=False,
            wrapper_stubbed_calls=['0x0807155C predicate','0x080184D4 playback execution'],
            wrapper_object='zeroed except five nonzero sprite handles and identical CF6/CF7 style bytes',
            wrapper_playback_arg=0,wrapper_predicate_values=[0,1]),
        summary=dict(second_loader_cases=len(second),second_loader_resources=len(selected),
            additional_resources=len(selected-previous),combined_battle_resources=len(selected|previous),
            classified_battle_resources=len(all_battle),style_rows=len(rows),native_table_cases=STYLE_ROWS*6,
            action_wrapper_cases=len(actions),animation_calls=sum(len(r['animation_calls']) for r in actions)),
        second_loader_cases=second,style_rows=rows,action_wrapper_cases=actions,
        untraced_classified_battle_resources=sorted(all_battle-selected-previous))


def validate(root,data):
    classified=read(root/'art/library/original-classification.json')
    if data['schema_version']!=1 or data['rom_sha256']!=classified['rom_sha256']:raise ValueError('ROM/schema mismatch')
    for field,name in [('classification_sha256','original-classification.json'),('battle_graphics_sha256','battle-graphics.json')]:
        if data[field]!=digest(root/'art/library'/name):raise ValueError('stale source reference')
    known={e['id']:e for e in classified['entries'] if e['kind']=='sprite'}
    if [r['selector_id'] for r in data['second_loader_cases']]!=ENEMY_IDS+REJECTED_IDS:raise ValueError('second loader matrix mismatch')
    for r in data['second_loader_cases']:
        if r['official_name'] is not None:raise ValueError('unproven identity')
        if r['selector_id'] in REJECTED_IDS:
            if r['status']!='no_sprite_load' or r['table_reads'] or 'resource_id' in r:raise ValueError('invalid rejected case')
        else:
            if r['status']!='sprite_load_captured' or r['sprite_channel']!=1:raise ValueError('invalid second loader capture')
            resource=known.get(r['resource_id'],{})
            if resource.get('category')!='battle_actor' or r['table_reads']!=[dict(
                word_rom_offset=0x7AD18+(r['selector_id']-33)*4,pointer=resource['rom_offset']+0x8000000)]:
                raise ValueError('second loader table/resource mismatch')
    rows=data['style_rows']
    if [r['style_row'] for r in rows]!=list(range(STYLE_ROWS)):raise ValueError('style rows mismatch')
    raw=b''.join(struct.pack('<5h',*r['groups'])+bytes.fromhex(r['extra_bytes_hex']) for r in rows)
    for r in rows:
        if len(r['groups'])!=5 or r['rom_offset']!=ACTION_BASE+16*r['style_row'] or r['meaning'] is not None:
            raise ValueError('invalid style record')
        count=0
        while struct.unpack_from('<h',raw,r['style_row']*16+count*2)[0]!=-1:count+=1
        if r['native_count']!=count or r['count_crosses_row']!=bool(count>=8):raise ValueError('invalid native count')
    keys=[(r['style_row'],r['channel'],r['action_request'],r['predicate_7155c']) for r in data['action_wrapper_cases']]
    if set(keys)!=set(product(range(STYLE_ROWS),range(5),range(5),[0,1])) or len(keys)!=1450:raise ValueError('action matrix mismatch')
    for r in data['action_wrapper_cases']:
        # The table getter's first argument is unused. Real routing falls back
        # through 0x0806FC98, which returns style row 1, on the other branches.
        style=r['style_row'] if r['channel']==1 or (r['channel']==0 and r['predicate_7155c']) or (r['channel']==3 and not r['predicate_7155c']) else 1
        group=rows[style]['groups'][r['action_request']]
        calls=[] if r['channel'] not in (0,1,3) or group==-1 else [dict(
            sprite_pointer=0x200A000+r['channel']*0x100,playback_arg=0,group_index=group,frame_arg=0xFFFFFFFF)]
        if r['animation_calls']!=calls or r['native_return']!=int(bool(calls)):raise ValueError('invalid animation routing capture')
    for field in ('action_semantics_verified','character_identity_verified','resource_style_pairing_verified','style_table_boundary_exhaustive'):
        if data['contract'][field]:raise ValueError('unsupported semantic or coverage claim')
    old=read(root/'art/library/battle-graphics.json');previous={r['resource_id'] for r in old['battle_cases']}
    selected={r['resource_id'] for r in data['second_loader_cases'] if 'resource_id' in r}
    all_battle={k for k,v in known.items() if v['category']=='battle_actor'}
    expected=dict(second_loader_cases=68,second_loader_resources=len(selected),additional_resources=len(selected-previous),
        combined_battle_resources=len(selected|previous),classified_battle_resources=len(all_battle),style_rows=29,
        native_table_cases=174,action_wrapper_cases=1450,animation_calls=sum(len(r['animation_calls']) for r in data['action_wrapper_cases']))
    if data['summary']!=expected or data['untraced_classified_battle_resources']!=sorted(all_battle-selected-previous):raise ValueError('stale coverage summary')


def report(data):
    s=data['summary']
    lines=['# 第二战斗入口与动作请求整理','',
        f"第二入口 `0x0806555C` 核对 64 个有效编号与 4 个拒绝输入，捕获 {s['second_loader_resources']} 组图形，其中 {s['additional_resources']} 组补足上一批覆盖。",'',
        f"两个已查入口合计覆盖 {s['combined_battle_resources']} 组；视觉分类中的战斗图形共有 {s['classified_battle_resources']} 组。覆盖率只针对已分类战斗图形，不能当作全游戏战斗系统完成。",'',
        '## 第二入口','',
        '原生范围检查允许 33–96，读取 `0x0007AD18 + (编号−33)×4`，加载为精灵通道 1。0、32、97、0xFFFFFFFF 均提前返回且不读表。原代码有空指针回退首槽的路径，本批 64 个有效输入未遇空槽。', '',
        '本入口编号不直接解释为人物姓名；“敌方入口”仍是待结合调用者与角色数据确认的用途描述。','',
        '## 动作请求映射','',
        '发现 `0x0007AEB8` 起连续 29 行结构化记录：每行 16 字节，已核对前 5 个有符号短整数供原生 `0x0806F010` 查询，−1 表示该请求无动画组。后 6 字节保留原值，用途尚未解释。', '',
        '原生 `0x0806F038` 从行首连续扫描到第一个 −1，没有限制在 16 字节内；在本批某些输入会跨入下一行。因此其返回值单独保留，不能直接当成该行有效动作数，也不据此判定原游戏运行时存在错误。', '',
        '这 29 行是本轮核对范围；表的完整边界及所有运行时行号来源尚未证明。不能把所有非负数或尾部字节一律当成动画编号。', '',
        f"174 个原生表查询/计数用例通过；动作包装函数 `0x08065778` 另验证 {s['action_wrapper_cases']} 个输入，记录 {s['animation_calls']} 次播放调用。",'',
        '包装函数在本批输入中处理通道 0、1、3，通道 2、4 不发起播放调用；依据条件从对象 +0xCF6、+0xCF7 取得行号，另一支经原生 `0x0806FC98` 取得行号 1。请求映射为 −1 时提前返回。', '',
        '捕获的组号会传给 `0x080184D4`，写入精灵对象 +0x0C。播放函数本体未在这批包装函数测试中执行；时长、循环和视觉动作含义没有据此推定。', '',
        '| 行号 | 请求 0–4 对应组号 | 原生计数 | 未解释尾部字节 |','|---|---|---:|---|']
    lines += [f"| {r['style_row']} | {', '.join(str(v) for v in r['groups'])} | {r['native_count']} | {r['extra_bytes_hex']} |" for r in data['style_rows']]
    lines += ['','## 仍待整理','',
        '角色数据与行号、具体图形的配对；组号到攻击/受伤等动作含义；正式姓名；未覆盖战斗图形；特效、字库、文本、音频及地图通行边界。逐项保留未知，不将测试输入组合当作真实剧情状态。','',
        '未覆盖的已分类战斗图形：'+(', '.join(data['untraced_classified_battle_resources']) or '无（仅限当前分类集合）')+'。','',
        '机器证据见 [battle-actions.json](battle-actions.json)。完整整理包内打开 battle-actions/index.html 核对第二入口原图和动作请求矩阵。','']
    return '\n'.join(lines)


def preview(root,src,data):
    target=src/'battle-actions';target.mkdir(parents=True,exist_ok=True)
    known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']}
    pictures=[]
    for r in data['second_loader_cases']:
        if 'resource_id' in r:
            e=known[r['resource_id']]
            pictures.append(f'<tr><td>{r["selector_id"]}</td><td><img loading="lazy" src="../{e["extraction_relative_image"]}">{r["resource_id"]}</td></tr>')
    rows=''.join(f'<tr><td>{r["style_row"]}</td><td>{r["groups"]}</td><td>{r["native_count"]}</td></tr>' for r in data['style_rows'])
    cases=''.join(f'<tr><td>{r["style_row"]} / {r["channel"]} / {r["action_request"]} / {r["predicate_7155c"]}</td><td>{r["animation_calls"]}</td><td>{r["native_return"]}</td></tr>' for r in data['action_wrapper_cases'])
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>第二战斗入口与动作请求</title><style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}td{padding:8px;border-bottom:1px solid #555}img{max-width:160px;max-height:140px;image-rendering:pixelated;vertical-align:middle;margin-right:12px}</style>
<h1>第二战斗入口与动作请求</h1><p><a href="../index.html">返回素材库</a> · <a href="../BATTLE-ACTIONS.md">证据范围与待查项</a></p><p>人物姓名、动作含义和图形与行号的配对尚未确认。</p><h2>第二入口原图</h2><table>'''+''.join(pictures)+'</table><h2>动作请求表：行号 / 五个请求组号 / 原生计数</h2><table>'+rows+'</table><details><summary>展开 1450 个动作包装函数用例</summary><p>输入：行号 / 通道 / 请求 / 条件返回值</p><table>'+cases+'</table></details></html>'
    (target/'index.html').write_text(page,encoding='utf-8')
    (target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/battle-actions.json'
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes());validate(root,data);text=report(data)
    if args.check:
        if path.with_name('BATTLE-ACTIONS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('BATTLE-ACTIONS.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('BATTLE_ACTIONS: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
