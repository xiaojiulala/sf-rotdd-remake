#!/usr/bin/env python3
"""Link controlled battle records to native style selectors and bounds checks."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe


def animation_catalog(root):
    return {g['id']:g['animations'] for g in read(root/'art/library/original-audit.json')['sprite_groups'] if g['category']=='battle_actor'}


def catalog_hash(catalog):
    return hashlib.sha256(json.dumps(catalog,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def bounds(groups,animations):
    return [{'request':i,'group_index':g,'status':'no_animation' if g==-1 else 'in_bounds' if 0<=g<len(animations) else 'out_of_bounds',
             'forms':sorted({f['form'] for f in animations[g]['frames']}) if 0<=g<len(animations) else []}
            for i,g in enumerate(groups)]


def build(root,rom):
    old=read(root/'art/library/battle-graphics.json');second=read(root/'art/library/battle-actions.json')
    if hashlib.sha256(rom).hexdigest()!=old['rom_sha256']:raise ValueError('ROM mismatch')
    catalog=animation_catalog(root);p=LoaderProbe(rom);profiles={};variants=[]
    def profile(ident,flag,arg5):
        key=(ident,flag,arg5)
        if key in profiles:return profiles[key]['id']
        record=bytearray(72)
        struct.pack_into('<I',record,0,ident);struct.pack_into('<I',record,4,ident)
        record[0x31]=flag;struct.pack_into('<I',record,0x3C,arg5)
        p.cpu.mem_write(0x2004000,bytes(record))
        result=dict(id=f'record.{ident:03d}.{flag}.{arg5:02d}',fields={'00':ident,'04':ident,'31':flag,'3C':arg5},styles_cf6=[],styles_cf7=[])
        for mode in range(9):
            for address,field in [(0x806F694,'styles_cf6'),(0x806FA6C,'styles_cf7')]:
                for reg,value in zip(p.regs,(0x2008000,0x2004000,mode,0)):p.cpu.reg_write(reg,value)
                p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
                p.cpu.emu_start(address|1,0x3000000,count=2000)
                if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError('record mapper did not return')
                value=p.cpu.reg_read(p.regs[0])
                if not 0<=value<len(second['style_rows']):raise ValueError('style outside audited rows')
                result[field].append(value)
        profiles[key]=result
        return result['id']
    for source_index,r in enumerate(old['battle_cases']):
        variants.append(dict(source='first_loader',source_case_index=source_index,profile_id=profile(r['selector_id'],r['arg3_flag'],r['arg5']),
            resource_id=r['resource_id'],object_cf0=r['object_cf0'],predicate_71668=r['predicate_71668']))
    for source_index,r in enumerate(second['second_loader_cases']):
        if 'resource_id' in r:variants.append(dict(source='second_loader',source_case_index=source_index,
            profile_id=profile(r['selector_id'],0,0),resource_id=r['resource_id'],object_cf0=0,predicate_71668=None))
    lookup={v['id']:v for v in profiles.values()}
    check_sets={}
    for variant in variants:
        row_ids=lookup[variant['profile_id']]['styles_cf6']
        key=(variant['resource_id'],tuple(row_ids))
        if key not in check_sets:
            check_sets[key]=dict(id=f'check.{len(check_sets):04d}',resource_id=variant['resource_id'],
                cf6_checks=[dict(mode=mode,style_row=row,requests=bounds(second['style_rows'][row]['groups'],catalog[variant['resource_id']])) for mode,row in enumerate(row_ids)])
        variant['cf6_check_set_id']=check_sets[key]['id']
        variant['runtime_feasibility_verified']=False
    checks_by_id={c['id']:c for c in check_sets.values()}
    counts=Counter(check['status'] for v in variants for mode in checks_by_id[v['cf6_check_set_id']]['cf6_checks'] for check in mode['requests'])
    return dict(schema_version=1,rom_sha256=old['rom_sha256'],
        battle_graphics_sha256=digest(root/'art/library/battle-graphics.json'),battle_actions_sha256=digest(root/'art/library/battle-actions.json'),
        animation_catalog_sha256=catalog_hash(catalog),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in [(0x6F694,0x6FD84),(0x62BB2,0x62BE6)]],
        contract=dict(record_size=72,mode_inputs=list(range(9)),record_other_bytes=0,
            field00_equals_field04='controlled test assumption; not a proven runtime invariant',
            cf6_mapper=0x806F694,cf7_mapper=0x806FA6C,initialization_evidence=[0x8062BBE,0x8062BC8,0x8062BDC,0x8062BE4],
            engine_calls_stubbed=[],runtime_feasibility_verified=False,character_names_verified=False,action_meanings_verified=False,
            cf7_paired_with_body_resource=False,in_bounds_means_runtime_valid=False,
            bounds_scope='CF6 requests checked against selected body graphic ANIM groups; CF7 recorded separately without pairing'),
        summary=dict(record_profiles=len(profiles),native_mapper_calls=len(profiles)*18,variants=len(variants),
            resources=len({v['resource_id'] for v in variants}),request_bounds=dict(sorted(counts.items()))),
        profiles=list(profiles.values()),check_sets=list(check_sets.values()),variants=variants)


def validate(root,data):
    for field,name in [('battle_graphics_sha256','battle-graphics.json'),('battle_actions_sha256','battle-actions.json')]:
        if data[field]!=digest(root/'art/library'/name):raise ValueError('stale record source')
    old=read(root/'art/library/battle-graphics.json');second=read(root/'art/library/battle-actions.json');catalog=animation_catalog(root)
    if data['schema_version']!=1 or data['rom_sha256']!=old['rom_sha256'] or data['animation_catalog_sha256']!=catalog_hash(catalog):raise ValueError('stale ROM or animation catalog')
    profiles={p['id']:p for p in data['profiles']}
    check_sets={c['id']:c for c in data['check_sets']}
    if len(check_sets)!=len(data['check_sets']):raise ValueError('duplicate check sets')
    if len(profiles)!=len(data['profiles']):raise ValueError('duplicate record profiles')
    for p in profiles.values():
        if len(p['styles_cf6'])!=9 or len(p['styles_cf7'])!=9 or any(not 0<=row<29 for row in p['styles_cf6']+p['styles_cf7']):raise ValueError('invalid native styles')
    expected=[('first_loader',i,r) for i,r in enumerate(old['battle_cases'])]+[('second_loader',i,r) for i,r in enumerate(second['second_loader_cases']) if 'resource_id' in r]
    if len(data['variants'])!=len(expected):raise ValueError('record variant coverage mismatch')
    for v,(source,index,r) in zip(data['variants'],expected):
        if (v['source'],v['source_case_index'],v['resource_id'])!=(source,index,r['resource_id']):raise ValueError('variant source mismatch')
        flag=r['arg3_flag'] if source=='first_loader' else 0;arg5=r['arg5'] if source=='first_loader' else 0
        p=profiles[v['profile_id']]
        if p['fields']!={'00':r['selector_id'],'04':r['selector_id'],'31':flag,'3C':arg5}:raise ValueError('record fields differ from graphic selection inputs')
        checks=[dict(mode=mode,style_row=row,requests=bounds(second['style_rows'][row]['groups'],catalog[v['resource_id']])) for mode,row in enumerate(p['styles_cf6'])]
        actual=check_sets[v['cf6_check_set_id']]
        if actual['resource_id']!=v['resource_id'] or actual['cf6_checks']!=checks:raise ValueError('invalid animation bounds evidence')
        if v['runtime_feasibility_verified']:raise ValueError('unproven runtime pairing')
    for field in ('runtime_feasibility_verified','character_names_verified','action_meanings_verified','cf7_paired_with_body_resource','in_bounds_means_runtime_valid'):
        if data['contract'][field]:raise ValueError('unsupported semantic or pairing claim')
    counts=Counter(c['status'] for v in data['variants'] for mode in check_sets[v['cf6_check_set_id']]['cf6_checks'] for c in mode['requests'])
    expected_summary=dict(record_profiles=len(profiles),native_mapper_calls=len(profiles)*18,variants=len(expected),resources=len({v['resource_id'] for v in data['variants']}),request_bounds=dict(sorted(counts.items())))
    if data['summary']!=expected_summary:raise ValueError('stale record summary')


def report(data):
    s=data['summary']
    return '\n'.join(['# 角色记录与战斗动作配置','',
        f"{s['record_profiles']} 份受控记录完成 {s['native_mapper_calls']} 次原生行号计算，关联 {s['variants']} 个加载输入分支，涉及 {s['resources']} 组战斗图形。",'',
        '原初始化代码在 0x08062BBE/0x08062BC8 将 0x0806F694 的结果写入对象 +0xCF6，在 0x08062BDC/0x08062BE4 将 0x0806FA6C 的结果写入 +0xCF7。本轮实际执行这两个行号函数，未替换其子调用。','',
        '## 证据范围','',
        '输入记录为 72 字节：+0x00 与 +0x04 均设为本次加载编号，+0x31 对应测试标志，+0x3C 对应第 5 参数；其他字节为零。两个字段相等仅是受控输入约定，尚未证实为真实记录的不变量。模式参数测试 0–8。','',
        '图形分支来自先前原生加载验证，以编号、标志与第 5 参数连接同一份受控记录。此关联描述原代码在指定输入下的结果，不代表该组合在游戏剧情中会发生。','',
        '## 动画组边界检查','',
        '将 CF6 行号的五个请求组号与图形真实 ANIM 组数逐项比对，并保留对应原始形态编号。CF7 的行号单独记录，尚不与主体图形配对。','',
        '| 结果 | 请求数 |','|---|---:|',
        *[f'| {k} | {v} |' for k,v in s['request_bounds'].items()], '',
        'in_bounds 仅表示动画组编号存在；no_animation 表示原值为 −1；out_of_bounds 表示该受控组合不能直接套用到该图形。所有越界组合保留用于调查，不自动修正、删除或作为移植默认配置。','',
        '## 尚未确认','',
        '真实角色记录来源及取值、正式姓名、模式对应的动作含义、CF7 图层配对、播放时序与条件。因此目前不能按这些测试直接生成可用于全游戏的角色动画配置。','',
        '机器数据见 [battle-records.json](battle-records.json)。完整包打开 battle-records/index.html 可逐图查看模式、行号、组号和边界状态。',''])


def preview(root,src,data):
    target=src/'battle-records';target.mkdir(parents=True,exist_ok=True)
    known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']}
    profiles={p['id']:p for p in data['profiles']};sections=[]
    check_sets={c['id']:c for c in data['check_sets']}
    for resource in sorted({v['resource_id'] for v in data['variants']}):
        rows=[]
        for v in data['variants']:
            if v['resource_id']!=resource:continue
            p=profiles[v['profile_id']]
            out=sum(c['status']=='out_of_bounds' for mode in check_sets[v['cf6_check_set_id']]['cf6_checks'] for c in mode['requests'])
            rows.append(f'<tr><td>{v["source"]} #{v["source_case_index"]}</td><td>{p["fields"]}</td><td>{p["styles_cf6"]}</td><td>{p["styles_cf7"]}</td><td>{out}</td></tr>')
        sections.append(f'<details><summary>{resource}</summary><img loading="lazy" src="../{known[resource]["extraction_relative_image"]}"><table><tr><th>来源</th><th>受控字段</th><th>模式0–8的CF6行号</th><th>CF7行号</th><th>越界请求数</th></tr>'+''.join(rows)+'</table></details>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>角色记录与动作配置核对</title><style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}td{padding:8px;border-bottom:1px solid #555}details{margin:12px 0}img{image-rendering:pixelated;max-width:200px;max-height:180px}</style><h1>角色记录与动作配置核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../BATTLE-RECORDS.md">证据范围与边界检查</a> · <a href="../battle-records.json">完整逐请求机器数据</a></p><p>所有记录都是受控输入；真实剧情可达性、人物姓名、动作含义未确认。组号存在不等于该配置适合实际游戏。</p>'''+''.join(sections)+'</html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/battle-records.json'
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes());validate(root,data);text=report(data)
    if args.check:
        if path.with_name('BATTLE-RECORDS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('BATTLE-RECORDS.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('BATTLE_RECORDS: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
