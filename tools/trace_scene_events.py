#!/usr/bin/env python3
"""Extract scene patch commands and conservative script-context witnesses."""
import argparse
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import re
import struct

try:
    from .classify_original_assets import read, digest
    from .investigate_original_gaps import LoaderProbe, ResourceError
except ImportError:
    from classify_original_assets import read, digest
    from investigate_original_gaps import LoaderProbe, ResourceError


SCRIPT_OFFSET=0x3BD820
SCRIPT_SIZE=300676


def literal(text):
    text=text.strip()
    return int(text.lstrip('&$@')) if re.fullmatch(r'[&$@]?-?\d+',text) else None


def parse_script(raw,offset=0):
    """Keep byte offsets and lexical guards; never evaluate state variables."""
    records=[];labels={};cursor=offset;label=None
    for number,line in enumerate(raw.splitlines(keepends=True),1):
        text=line.decode('ascii').strip()
        item={'line':number,'rom_offset':cursor,'text':text,'label':label,'opcode':None,'arguments':[]}
        match=re.fullmatch(r'@(\d+)',text)
        if match:
            label=int(match[1]);item['label']=label
            if label in labels:raise ValueError('duplicate script label')
            labels[label]=len(records)
        else:
            match=re.fullmatch(r'(\d+)(?:\s+(.*))?',text)
            if match:
                item['opcode']=int(match[1]);item['arguments']=[p.strip() for p in (match[2] or '').split(',') if p.strip()]
        records.append(item);cursor+=len(line)
    stack=[];pairs={}
    for i,item in enumerate(records):
        if item['text']=='{':stack.append(i)
        elif item['text']=='}':
            if not stack:raise ValueError('unmatched script close brace')
            opening=stack.pop();pairs[opening]=i
    if stack:raise ValueError('unmatched script open brace')
    def next_nonempty(i):
        while i<len(records) and not records[i]['text']:i+=1
        return i
    conditional={};after_true={};guard_regions=[]
    for i,item in enumerate(records):
        if item['opcode']!=2:continue
        opening=next_nonempty(i+1)
        if opening not in pairs:raise ValueError('conditional without brace block')
        end=pairs[opening];following=next_nonempty(end+1)
        alternate=next_nonempty(following+1) if following<len(records) and records[following]['opcode']==0 else len(records)
        has_else=alternate in pairs
        after=pairs[alternate]+1 if has_else else end+1
        conditional[i]=(opening+1,alternate+1 if has_else else after)
        after_true[end]=after
        guard_regions.append((opening,end,i,True))
        if has_else:guard_regions.append((alternate,pairs[alternate],i,False))
    for i,item in enumerate(records):
        item['lexical_guards']=[{'line':records[owner]['line'],'expression':records[owner]['text'][1:].strip(),'branch':branch}
                                for start,end,owner,branch in guard_regions if start<i<end]
    return records,labels,conditional,after_true


def source(item):
    return {k:item[k] for k in ('line','rom_offset','label','text','lexical_guards')}


def trace_contexts(records,labels,conditional,after_true,limit=750000,observed_opcodes=(37,)):
    """Track known loads across labels/calls without claiming runtime feasibility."""
    queue=deque();visited=set();contexts={};limits=Counter()
    for start in labels.values():queue.append((start,None,(),(),False,()))
    while queue:
        pc,base,loads,stack,callback,path=queue.popleft()
        key=(pc,base,loads,stack,callback)
        if key in visited or pc>=len(records):continue
        visited.add(key)
        if len(visited)>limit:raise ValueError('script analysis limit reached; no complete-coverage claim allowed')
        item=records[pc];op=item['opcode'];args=item['arguments']
        def advance(target=pc+1,newloads=loads,newstack=stack,newcallback=callback,newpath=path,newbase=base):
            queue.append((target,newbase,newloads,newstack,newcallback,newpath[-40:]))
        if op==33:
            known=len(args)==1 and literal(args[0]) is not None
            advance(newbase=pc if known else None,newloads=(),newcallback=False,newpath=(pc,));continue
        if op==36:
            if len(loads)>=3:
                limits['more_than_three_auxiliary_loads']+=1;continue
            advance(newloads=loads+(pc,),newpath=path+(pc,));continue
        if op==38:
            advance(newloads=(),newpath=path+(pc,));continue
        if op in observed_opcodes and base is not None:
            context_key=(base,loads,callback)
            contexts.setdefault(pc,{})[context_key]={'base_line_index':base,'auxiliary_line_indices':list(loads),
                'evidence':'registration_context_candidate' if callback else 'script_control_flow_witness',
                'witness_lines':[records[p]['line'] for p in path],
                'runtime_reachability_verified':False}
        if op in (3,152):
            destination=literal(args[0]) if args else None
            if destination not in labels:
                limits['dynamic_or_missing_jump']+=1;continue
            if op==3:
                if len(stack)>=10:limits['call_depth_limit']+=1;continue
                advance(labels[destination],newstack=stack+(pc+1,),newpath=path+(pc,))
            else:advance(labels[destination],newpath=path+(pc,))
            continue
        if op==51:continue
        if op==4:
            if stack:advance(stack[-1],newstack=stack[:-1],newpath=path+(pc,))
            continue
        if op==2:
            for target in conditional[pc]:advance(target,newpath=path+(pc,))
            continue
        if pc in after_true:
            advance(after_true[pc]);continue
        # Event labels are potential future entries, not synchronous calls.
        if op in (77,78,79,80,92):
            targets=[literal(arg) for arg in args if re.fullmatch(r'@\d+',arg)]
            for target in targets:
                if target in labels:advance(labels[target],newstack=(),newcallback=True,newpath=path+(pc,))
        advance()
    return contexts,{'visited_states':len(visited),'bounded_paths':dict(limits)}


def verify_vm_dispatch(rom,commands):
    from unicorn import UC_HOOK_CODE
    probe=LoaderProbe(rom);cpu=probe.cpu;captured=[]
    context=0x2400000;global_pointer=0x2500000;game_object=0x2500100
    cpu.mem_write(global_pointer,struct.pack('<I',game_object))
    def hook(cpu,address,size,unused):
        args=[cpu.reg_read(reg) for reg in probe.regs]
        if address==0x801C874:cpu.reg_write(probe.regs[0],global_pointer)
        elif address in (0x801CC98,0x80020F0,0x8002128):captured.append((address,args))
        cpu.reg_write(probe.pc,cpu.reg_read(probe.lr))
    for address in (0x8038434,0x801C874,0x801CAE8,0x801C898,0x801CC98,0x80020F0,0x8002128,0x800EEA0,0x800FF04):
        cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
    unique=sorted({(op,tuple(values)) for op,values in commands})
    results=[]
    for op,values in unique:
        cpu.mem_write(context,bytes(0x800))
        cpu.mem_write(context+0x84,struct.pack('<I',0xFFFFFFFF))
        cpu.mem_write(context+0x94,struct.pack('<I',0x2600000))
        cpu.mem_write(context+0x20,struct.pack('<I',op))
        cpu.mem_write(context+0x28,struct.pack('<'+'i'*len(values),*values))
        captured.clear();probe.call(0x800C64C,[context,0,0,0])
        if op==33:
            if cpu.reg_read(probe.regs[0])!=5:raise ResourceError('map command did not request async state 5')
            # Verify the forwarding wrapper used by state 5 at 0x0800F1C4.
            probe.call(0x8001810,[0x2600004,values[0],0,0])
            expected=(0x801CC98,[game_object,values[0]])
        elif op==36:expected=(0x801CC98,[game_object,values[0]])
        elif op==37:expected=(0x80020F0,[0x2600004,*values])
        else:expected=(0x8002128,[0x2600004])
        if len(captured)!=1 or captured[0][0]!=expected[0] or captured[0][1][:len(expected[1])]!=expected[1]:
            raise ResourceError('VM scene command arguments differ')
        results.append({'opcode':op,'arguments':list(values),'native_arguments_match':True})
    return results


def build(root,src,rom):
    index=read(root/'art/library/original-index.json')
    if hashlib.sha256(rom).hexdigest()!=index['rom_sha256']:raise ValueError('wrong ROM')
    raw=rom[SCRIPT_OFFSET:SCRIPT_OFFSET+SCRIPT_SIZE]
    if not raw.startswith(b'FileSize 300676   LabelNum 1613'):raise ValueError('unexpected event script header')
    records,labels,conditional,after_true=parse_script(raw,SCRIPT_OFFSET)
    if len(labels)!=1613:raise ValueError('script label count differs')
    contexts,analysis=trace_contexts(records,labels,conditional,after_true)
    investigation=read(root/'art/library/original-investigation.json')
    partial={s['selector_id']:s for s in investigation['partial_scenes']}
    scenes={s['scene_id']:s for s in read(src/'scenes/manifest.json')['scenes']}
    loads=[];placements=[];commands=[]
    for i,item in enumerate(records):
        op=item['opcode'];args=[literal(arg) for arg in item['arguments']]
        if op in (33,36,37,38) and all(value is not None for value in args):commands.append((op,args))
        if op==36:
            loads.append({**source(item),'selector_id':args[0] if len(args)==1 else None})
        if op!=37:continue
        row={**source(item),'id':f"rom.script.main.line.{item['line']:05d}",'arguments':args,
             'slot':args[0] if len(args)==3 else None,'tile_xy':args[1:] if len(args)==3 else None,'contexts':[]}
        for candidate in contexts.get(i,{}).values():
            base=records[candidate['base_line_index']]
            base_id=literal(base['arguments'][0])
            auxiliary=[records[p] for p in candidate['auxiliary_line_indices']]
            auxiliary_ids=[literal(a['arguments'][0]) if len(a['arguments'])==1 else None for a in auxiliary]
            item_context={**{k:v for k,v in candidate.items() if k not in ('base_line_index','auxiliary_line_indices')},
                          'base_selector_id':base_id,'base_load':source(base),'auxiliary_selector_ids':auxiliary_ids,
                          'auxiliary_loads':[source(a) for a in auxiliary]}
            if len(auxiliary_ids)==1 and auxiliary_ids[0] in partial and len(args)==3 and all(a is not None for a in args):
                patches=partial[auxiliary_ids[0]]['layers'];chosen=[];slots=Counter()
                for layer in patches:
                    slot=slots[layer['name']];slots[layer['name']]+=1
                    if slot==args[0]:chosen.append(layer)
                base_scene=scenes[base_id]
                selected=[]
                for layer in chosen:
                    base_layer=next((l for l in base_scene.get('layers',[]) if l['name']==layer['name']),None)
                    x,y=args[1:]
                    selected.append({'name':layer['name'],'map_offset':layer['map_offset'],'width':layer['width'],'height':layer['height'],
                        'map_file':layer['map_file'],'attributes':layer['attributes'],
                        'within_base_bounds':bool(base_layer and 0<=x and 0<=y and x+layer['width']<=base_layer['width'] and y+layer['height']<=base_layer['height']),
                        'attribute_alignment_verified':x%2==0 and layer['width']%2==0})
                item_context['selected_layers']=selected
                item_context['single_auxiliary_recipe']=bool(selected) and len(selected)==len(slots)
            else:item_context['single_auxiliary_recipe']=False
            row['contexts'].append(item_context)
        placements.append(row)
    verification=verify_vm_dispatch(rom,commands)
    associated={sid for p in placements for c in p['contexts'] if c['single_auxiliary_recipe'] for sid in c['auxiliary_selector_ids']}
    data={'schema_version':1,'rom_sha256':index['rom_sha256'],'investigation_sha256':digest(root/'art/library/original-investigation.json'),
          'script':{'rom_offset':SCRIPT_OFFSET,'size':SCRIPT_SIZE,'sha256':hashlib.sha256(raw).hexdigest(),'labels':len(labels)},
          'summary':{'auxiliary_load_commands':len(loads),'patch_commands':len(placements),'partial_selectors_with_recipe_context':len(associated),
                     'native_dispatch_cases':len(verification),'patches_without_context':sum(not p['contexts'] for p in placements)},
          'opcode_contract':{'33':'asynchronous replacement map load','36':'load auxiliary layouts without replacing base graphics',
                             '37':'apply auxiliary slot at tile X,Y','38':'clear auxiliary buffers'},
          'analysis':analysis,'auxiliary_loads':loads,'placements':placements,'native_dispatch_verification':verification,
          'limitations':['Control-flow witnesses do not prove condition satisfiability or observed gameplay reachability.',
                         'Opcode 51 is conservatively treated as an engine-dependent termination point; continuation after it is not traced.',
                         'Registered-event contexts are candidates: actual state when the callback fires must be verified.',
                         'Coordinates come from script literals; this is not a complete event VM or collision interpretation.']}
    return data


def validate(root,data):
    index=read(root/'art/library/original-index.json')
    if data['rom_sha256']!=index['rom_sha256'] or data['investigation_sha256']!=digest(root/'art/library/original-investigation.json'):raise ValueError('stale scene events')
    if len({p['id'] for p in data['placements']})!=len(data['placements']):raise ValueError('duplicate script placement')
    for placement in data['placements']:
        if len(placement['arguments'])!=3 or any(type(v) is not int for v in placement['arguments']):raise ValueError('nonliteral placement')
        for context in placement['contexts']:
            if context['runtime_reachability_verified']:raise ValueError('runtime reachability has not been established')
    if not all(v['native_arguments_match'] for v in data['native_dispatch_verification']):raise ValueError('native VM arguments mismatch')


def report(data):
    s=data['summary']
    lines=['# 地图增量布局的事件脚本关联','',
           f"从 ROM 0x{SCRIPT_OFFSET:08X} 的 FileSize/LabelNum 明文事件文件提取：{data['script']['size']} 字节、{data['script']['labels']} 个标签。发现 {s['auxiliary_load_commands']} 条辅助布局加载指令和 {s['patch_commands']} 条补丁放置指令。",'',
           f"{s['partial_selectors_with_recipe_context']} 个增量入口找到了主地图与坐标的脚本路径上下文。原 VM 分派及参数转发完成 {s['native_dispatch_cases']} 组隔离核对；仍有 {s['patches_without_context']} 条放置指令的完整上下文未串通。",'',
           '33=异步更换主地图，36=装入辅助布局，37=按槽号和图块坐标应用，38=清理辅助布局。原始数值、字节偏移、标签、条件和路径证据全部保留。',
           '脚本路径关联不等于实际游戏运行验证：条件可满足性尚未求解；注册回调上下文仅是候选，不能直接自动用作默认状态。下表为单个辅助资源可解释的组合，非默认地图列表。','',
           '| 主地图 | 增量入口 | 槽号 | X,Y（图块） | 证据 | 脚本行 |','|---:|---:|---:|---|---|---:|']
    rows=set()
    for p in data['placements']:
        for c in p['contexts']:
            if not c['single_auxiliary_recipe']:continue
            row=(c['base_selector_id'],c['auxiliary_selector_ids'][0],p['slot'],*p['tile_xy'],c['evidence'],p['line'])
            if row in rows:continue
            rows.add(row);b,a,slot,x,y,evidence,line=row
            lines.append(f'| {b} | {a} | {slot} | {x}, {y} | {evidence} | {line} |')
    lines+=['','[机器可读路径与指令](scene-events.json)。`script_control_flow_witness` 表示找到加载/调用/跳转组成的静态路径；`registration_context_candidate` 还依赖事件触发时状态。',
            '分析在指令 51 处保守停止，未模拟其后与引擎对象交互的继续执行。当前未串通的放置点逐项留在 placements；不以最近出现的加载指令补齐。','']
    return '\n'.join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--src',type=Path);parser.add_argument('--rom',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=args.root.resolve();path=root/'art/library/scene-events.json'
    if args.check:
        data=read(path);validate(root,data)
        if (path.parent/'SCENE-EVENTS.md').read_text(encoding='utf-8')!=report(data):raise ValueError('stale scene event report')
    else:
        if args.src is None or args.rom is None:parser.error('--src and --rom required')
        data=build(root,args.src,args.rom.read_bytes());validate(root,data)
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');(path.parent/'SCENE-EVENTS.md').write_text(report(data),encoding='utf-8')
    print('SCENE_EVENTS: PASSED '+json.dumps(data['summary'],sort_keys=True))
    return 0


if __name__=='__main__':raise SystemExit(main())
