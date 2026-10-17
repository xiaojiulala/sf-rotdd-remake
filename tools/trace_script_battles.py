#!/usr/bin/env python3
"""Reconstruct battle presentation records from original event-script literals."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
    from .link_battle_records import animation_catalog,catalog_hash
    from .trace_scene_events import SCRIPT_OFFSET,SCRIPT_SIZE,literal
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe
    from link_battle_records import animation_catalog,catalog_hash
    from trace_scene_events import SCRIPT_OFFSET,SCRIPT_SIZE,literal


def script_recipes(raw,offset=0):
    """Collect lexical construction recipes; never claim control-flow reachability."""
    label=None;pending=[];other=[];result=[];cursor=offset
    for number,line in enumerate(raw.splitlines(keepends=True),1):
        text=line.decode('ascii').strip();loc=cursor;cursor+=len(line)
        if re.fullmatch(r'@\d+',text):label=int(text[1:]);pending=[];other=[];continue
        match=re.fullmatch(r'(\d+)(?:\s+(.*))?',text)
        if not match:continue
        op=int(match[1]);args=[a.strip() for a in (match[2] or '').split(',') if a.strip()]
        if op==187:pending=[];other=[]
        if op not in (187,188,17,189):
            if pending:other.append(dict(line=number,opcode=op))
            continue
        if op!=187 and not pending:continue
        values=[literal(a) for a in args]
        if any(v is None for v in values):pending=[];continue
        expected={187:7,188:5,17:0,189:0}[op]
        if len(values)!=expected:raise ValueError('unexpected script argument count')
        pending.append(dict(line=number,rom_offset=loc,opcode=op,arguments=values,text=text))
        if op==189:
            if [c['opcode'] for c in pending].count(188)!=1:raise ValueError('ambiguous second record')
            result.append(dict(id=f'script.battle.{label}.{number}',label=label,start_line=pending[0]['line'],
                submit_line=number,commands=pending.copy(),intervening_opcodes=other.copy(),script_execution_verified=False))
            pending=[];other=[]
    return result


class ScriptBattleProbe:
    def __init__(self,rom,known,catalog):
        from unicorn import UC_HOOK_CODE
        self.p=p=LoaderProbe(rom);self.known=known;self.catalog=catalog
        self.cursor=0x2200000;self.snapshots=[];self.loads=[];self.sprites={};self.playbacks=[]
        self.vm=0x2004000;self.obj=0x2010000
        def hook(cpu,address,size,unused):
            args=[cpu.reg_read(reg) for reg in p.regs]
            if address==0x8000440:
                length=args[0]
                if not 0<length<=0xC50:raise ValueError('unexpected allocation')
                pointer=self.cursor;self.cursor+=(length+31)//32*32
                cpu.mem_write(pointer,bytes(length));cpu.reg_write(p.regs[0],pointer)
            elif address==0x801829C:pass
            elif address==0x80628FC:self.snapshots.append(bytes(cpu.mem_read(args[1],0xC50)))
            elif address==0x801868C:
                offset=args[1]-0x8000000
                if offset not in known:raise ValueError('unknown script battle sprite')
                resource=known[offset]['id'];self.sprites[args[0]]=resource
                self.loads.append(dict(resource_id=resource,loader_channel=args[2]))
            elif address==0x80184D4:
                if args[0] not in self.sprites:raise ValueError('untracked playback target')
                resource=self.sprites[args[0]];group=args[2];animations=catalog[resource]
                self.playbacks.append(dict(resource_id=resource,group_index=group,
                    status='in_bounds' if group<len(animations) else 'out_of_bounds',
                    forms=sorted({f['form'] for f in animations[group]['frames']}) if group<len(animations) else []))
            cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        for address in (0x8000440,0x8000460,0x801829C,0x80628FC,0x801868C,0x80184D4):
            p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
        # Original BX dispatch and 0x08009024 wrapper execute unchanged.
        p.cpu.mem_write(0x200A000,struct.pack('<II',0x200B000,self.obj))
        p.cpu.mem_write(0x200B034,struct.pack('<I',0x8009025))

    def call(self,address,args=(),stack=()):
        p=self.p
        for reg,value in zip(p.regs,list(args)+[0]*4):p.cpu.reg_write(reg,value)
        p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
        for i,value in enumerate(stack):p.cpu.mem_write(0x3007000+i*4,struct.pack('<I',value))
        p.cpu.emu_start(address|1,0x3000000,count=30000)
        if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError(f'native script battle call did not return: {address:08X}')
        return p.cpu.reg_read(p.regs[0])

    def construct(self,recipe):
        p=self.p;self.cursor=0x2200000;self.snapshots=[]
        p.cpu.mem_write(self.vm,bytes(0x800));p.cpu.mem_write(self.vm+0xA0,struct.pack('<I',0x200A000))
        for command in recipe['commands']:
            p.cpu.mem_write(self.vm+0x20,struct.pack('<I',command['opcode']))
            p.cpu.mem_write(self.vm+0x28,bytes(0x40))
            for i,value in enumerate(command['arguments']):p.cpu.mem_write(self.vm+0x28+i*4,struct.pack('<i',value))
            self.call(0x800C64C,[self.vm])
        if len(self.snapshots)!=1:raise ValueError('expected one native record submission')
        return self.snapshots[0]

    def inspect(self,data):
        p=self.p;obj=self.obj;buf=obj+0x70;self.loads=[];self.sprites={}
        p.cpu.mem_write(obj,bytes(0x1000));p.cpu.mem_write(buf,data)
        first=self.call(0x8071478,[buf]);first_bytes=bytes(p.cpu.mem_read(first,72))
        mode_value=struct.unpack_from('<I',first_bytes,0x18)[0]
        cf0=self.call(0x8065A68,[obj,mode_value])
        if cf0==0xFFFFFFFF:raise ValueError('unhandled native state repair; extend with evidence')
        p.cpu.mem_write(obj+0xCF0,struct.pack('<I',cf0))
        helper_results=[]
        for helper,loader in [(0x8071498,0x8065464),(0x80714D8,0x806555C)]:
            pointer=self.call(helper,[buf])
            if not pointer:continue
            rec=bytes(p.cpu.mem_read(pointer,72));ident=struct.unpack_from('<I',rec,4)[0]
            before=len(self.loads)
            self.call(loader,[obj,ident,struct.unpack_from('<I',rec)[0],rec[0x31]],
                [struct.unpack_from('<I',rec,0x3C)[0],struct.unpack_from('<I',rec,0x38)[0]])
            if len(self.loads)!=before+1:raise ValueError('expected one selected body sprite')
            helper_results.append(dict(record_offset=pointer-buf,selector_id=ident,loader_entry=loader,**self.loads[-1]))
        action_cases=[];styles=[]
        for mode in range(9):
            cf6=self.call(0x806F694,[0x200D000,first,mode]);cf7=self.call(0x806FA6C,[0x200D000,first,mode])
            if max(cf6,cf7)>=29:raise ValueError('style outside audited rows')
            styles.append(dict(mode=mode,cf6=cf6,cf7=cf7))
            p.cpu.mem_write(obj+0xCF6,bytes([cf6,cf7]))
            for channel in (0,3):
                for request in range(5):
                    self.playbacks=[];returned=self.call(0x8065778,[obj,channel,0,request])
                    action_cases.append(dict(mode=mode,channel=channel,request=request,native_return=returned,
                        playback=self.playbacks[0] if self.playbacks else None))
        return dict(native_cf0=cf0,selected_bodies=helper_results,styles=styles,action_cases=action_cases)


def record_info(data,offset):
    rec=data[offset:offset+72]
    return dict(offset=offset,raw_hex=rec.hex(),field00=struct.unpack_from('<I',rec)[0],
        graphic_id=struct.unpack_from('<I',rec,4)[0],variant_flag=rec[0x31],
        field18=struct.unpack_from('<I',rec,0x18)[0],field3c=struct.unpack_from('<I',rec,0x3C)[0])


def build(root,rom,src):
    classified=read(root/'art/library/original-classification.json')
    if hashlib.sha256(rom).hexdigest()!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    raw=rom[SCRIPT_OFFSET:SCRIPT_OFFSET+SCRIPT_SIZE];recipes=script_recipes(raw,SCRIPT_OFFSET)
    catalog=animation_catalog(root);known={e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'}
    probe=ScriptBattleProbe(rom,known,catalog);target=src/'script-battles';target.mkdir(parents=True,exist_ok=True)
    for recipe in recipes:
        data=probe.construct(recipe);path=f"script-battles/{recipe['id']}.bin";(src/path).write_bytes(data)
        recipe.update(snapshot_file=path,snapshot_sha256=hashlib.sha256(data).hexdigest(),snapshot_size=len(data),
            records=[record_info(data,o) for o in (12,0xE4)],**probe.inspect(data))
    counts=Counter(c['playback']['status'] if c['playback'] else 'no_playback' for r in recipes for c in r['action_cases'])
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],
        classification_sha256=digest(root/'art/library/original-classification.json'),
        scene_events_sha256=digest(root/'art/library/scene-events.json'),animation_catalog_sha256=catalog_hash(catalog),
        script=dict(rom_offset=SCRIPT_OFFSET,size=SCRIPT_SIZE,sha256=hashlib.sha256(raw).hexdigest()),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in [(0xE6AA,0xE7B2),(0x71198,0x71478),(0x65A68,0x65D6C)]],
        contract=dict(source='original_script_literals',recipes_are_lexical=True,whole_script_execution_verified=False,
            record_constructor_executed=True,dispatch_wrapper_executed=True,native_condition_getters_stubbed=False,
            initialization_mode=0,additional_mode_sweep=list(range(1,9)),mode_sweep_reachability_verified=False,
            character_names_verified=False,action_meanings_verified=False,arena_zero_initialized=True,
            stubbed_services=['allocation/release','sprite init/resource upload','playback body','full battle scene init at handoff'],
            regular_battle_record_generator_verified=False),
        summary=dict(recipes=len(recipes),script_labels=sorted({r['label'] for r in recipes}),
            constructor_commands=sum(len(r['commands']) for r in recipes),body_selections=sum(len(r['selected_bodies']) for r in recipes),
            distinct_body_resources=len({b['resource_id'] for r in recipes for b in r['selected_bodies']}),
            action_cases=sum(len(r['action_cases']) for r in recipes),action_results=dict(sorted(counts.items()))),recipes=recipes)


def validate(root,data):
    if data['schema_version']!=1:raise ValueError('schema mismatch')
    for key,name in [('classification_sha256','original-classification.json'),('scene_events_sha256','scene-events.json')]:
        if data[key]!=digest(root/'art/library'/name):raise ValueError('stale source')
    catalog=animation_catalog(root)
    if data['animation_catalog_sha256']!=catalog_hash(catalog):raise ValueError('stale animation catalog')
    event=read(root/'art/library/scene-events.json')
    if data['rom_sha256']!=event['rom_sha256'] or data['script']['sha256']!=event['script']['sha256']:raise ValueError('ROM/script mismatch')
    for recipe in data['recipes']:
        if recipe['script_execution_verified']:raise ValueError('unproven full script execution')
        if [c['opcode'] for c in recipe['commands'] if c['opcode']!=17]!=[187,188,189]:raise ValueError('invalid constructor sequence')
        commands={c['opcode']:c for c in recipe['commands']}
        for record,op,offset in zip(recipe['records'],(187,188),(12,0xE4)):
            raw=bytes.fromhex(record['raw_hex']);args=commands[op]['arguments']
            if len(raw)!=72 or record['offset']!=offset or record_info(bytes(offset)+raw,offset)!=record:raise ValueError('invalid record fields')
            if record['field00']!=args[0] or record['graphic_id']!=args[0] or record['variant_flag']!=int(bool(args[1])):raise ValueError('record differs from script literals')
        if len(recipe['styles'])!=9 or [s['mode'] for s in recipe['styles']]!=list(range(9)):raise ValueError('style coverage mismatch')
        if len(recipe['action_cases'])!=90 or {(c['mode'],c['channel'],c['request']) for c in recipe['action_cases']}!={(m,ch,q) for m in range(9) for ch in (0,3) for q in range(5)}:raise ValueError('routing coverage mismatch')
        resources={r['resource_id'] for r in recipe['selected_bodies']}
        for case in recipe['action_cases']:
            call=case['playback']
            if case['native_return']!=int(call is not None):raise ValueError('playback return mismatch')
            if call:
                if call['resource_id'] not in resources:raise ValueError('playback not linked to selected graphic')
                anims=catalog[call['resource_id']];g=call['group_index'];inside=0<=g<len(anims)
                if call['status']!=('in_bounds' if inside else 'out_of_bounds') or call['forms']!=(sorted({f['form'] for f in anims[g]['frames']}) if inside else []):raise ValueError('invalid playback bounds')
    for key in ('whole_script_execution_verified','mode_sweep_reachability_verified','character_names_verified','action_meanings_verified','regular_battle_record_generator_verified'):
        if data['contract'][key]:raise ValueError('unsupported runtime or semantic claim')
    if data['contract']['native_condition_getters_stubbed']:raise ValueError('native conditions must execute')
    counts=Counter(c['playback']['status'] if c['playback'] else 'no_playback' for r in data['recipes'] for c in r['action_cases'])
    expected=dict(recipes=len(data['recipes']),script_labels=sorted({r['label'] for r in data['recipes']}),constructor_commands=sum(len(r['commands']) for r in data['recipes']),
        body_selections=sum(len(r['selected_bodies']) for r in data['recipes']),distinct_body_resources=len({b['resource_id'] for r in data['recipes'] for b in r['selected_bodies']}),
        action_cases=sum(len(r['action_cases']) for r in data['recipes']),action_results=dict(sorted(counts.items())))
    if data['summary']!=expected:raise ValueError('stale summary')


def report(data):
    s=data['summary'];lines=['# 原事件脚本的战斗演出记录','',
        f"找到 {s['recipes']} 组原脚本字面量构造序列，来自标签 {s['script_labels']}。原分派器完成 {s['constructor_commands']} 条指令执行，产生 {s['body_selections']} 次主体图形选择，涉及 {s['distinct_body_resources']} 组不同图形。",'',
        '## 来源与验证','',
        '原指令 187 构造第一条记录，188 构造第二条，部分序列还执行 17 修改状态，189 经原虚调用与 0x08009024 包装器提交数据。原 0x08071198 构造器实际执行，3152 字节数据快照随包保留。', '',
        '使用原记录访问器、0x08065A68 状态计算、图形加载选择器与动作行号函数。0x08071668、0x0807155C 等条件函数执行原代码，没有人为指定真假。图形上传、播放本体、分配释放与整个场景初始化仍隔离。', '',
        '这比人工组合字段更接近原始数据来源，但只验证了同标签内字面量序列的构造结果。未运行完整剧情、判断触发条件或证明演出可达性；不等同于常规战斗记录生成器已查清。', '',
        f"动作路由另核对 {s['action_cases']} 个输入；模式 0 对应已查初始化调用，模式 1–8 为额外扫描，尚未确认各模式在本演出中的可达性。", '',
        '| 路由结果 | 请求数 |','|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in s['action_results'].items()]
    lines += ['', '## 脚本来源清单', '', '| 标签 | 提交行 | 第一编号 | 第二编号 | 原计算状态 | 主体资源数 |','|---|---:|---:|---:|---:|---:|']
    lines += [f"| {r['label']} | {r['submit_line']} | {r['records'][0]['graphic_id']} | {r['records'][1]['graphic_id']} | {r['native_cf0']} | {len(r['selected_bodies'])} |" for r in data['recipes']]
    lines += ['', '人物姓名与具体动作含义仍待查。所有图形、组号和状态均保留原值；模式扫描中的不匹配不能直接认定为原游戏错误。', '',
        '机器证据见 [script-battles.json](script-battles.json)。完整包打开 script-battles/index.html 可查看双方原图、脚本指令和逐请求路由。','']
    return '\n'.join(lines)


def preview(root,src,data):
    known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']};sections=[]
    for recipe in data['recipes']:
        images=''.join(f'<figure><img loading="lazy" src="../{known[b["resource_id"]]["extraction_relative_image"]}"><figcaption>编号 {b["selector_id"]} / {b["resource_id"]}</figcaption></figure>' for b in recipe['selected_bodies'])
        commands='\n'.join(f"{c['line']}: {c['text']}" for c in recipe['commands'])
        rows=''.join(f'<tr><td>{c["mode"]}</td><td>{c["channel"]}</td><td>{c["request"]}</td><td>{c["playback"]}</td></tr>' for c in recipe['action_cases'])
        sections.append(f'<h2>标签 {recipe["label"]} / 行 {recipe["submit_line"]}</h2><div class="pair">{images}</div><pre>{commands}</pre><p><a href="{recipe["id"]}.bin">原构造数据快照</a></p><details><summary>展开动作路由（模式／通道／请求／原图与组号）</summary><table>{rows}</table></details>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原脚本战斗演出核对</title><style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}.pair{display:flex;gap:20px;flex-wrap:wrap}img{image-rendering:pixelated;max-width:240px;max-height:200px}td{padding:6px;border-bottom:1px solid #555}pre{white-space:pre-wrap}</style><h1>原脚本战斗演出核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../SCRIPT-BATTLES.md">证据与范围</a></p><p>参数来自原事件脚本，记录由原构造代码产生；完整剧情执行、人物姓名与模式可达性未确认。</p>'''+''.join(sections)+'</html>'
    (src/'script-battles/index.html').write_text(page,encoding='utf-8');(src/'script-battles/manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/script-battles.json'
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('SCRIPT-BATTLES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('SCRIPT-BATTLES.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('SCRIPT_BATTLES: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
