#!/usr/bin/env python3
"""Preserve native incremental attribute sources and single-patch read changes."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import numpy as np
from PIL import Image
try:
    from .catalog_map_attributes import MapProbe, CONTEXT, COLORS, sha, storage_values, query_values, histogram, save_images
    from .catalog_people_ui import read, digest
    from .assemble_rotdd import resolve_scenes, parse_layout
    from .investigate_original_gaps import patch_rectangle
except ImportError:
    from catalog_map_attributes import MapProbe, CONTEXT, COLORS, sha, storage_values, query_values, histogram, save_images
    from catalog_people_ui import read, digest
    from assemble_rotdd import resolve_scenes, parse_layout
    from investigate_original_gaps import patch_rectangle


def materialize(a):return a['data']+bytes(int(a['implicit_last_zero']))


def changes(before, after, width):
    indices=[i for i,(a,b) in enumerate(zip(before,after)) if a!=b]
    if len(before)!=len(after):raise ValueError('incompatible change matrices')
    return dict(cells=len(indices),bounds_xyxy=[min(i%width for i in indices),min(i//width for i in indices),max(i%width for i in indices),max(i//width for i in indices)] if indices else None,
                transitions=dict(sorted(Counter(f'{before[i]}>{after[i]}' for i in indices).items())))


def coverage(root, sources):
    base=read(root/'art/library/map-attributes.json');uses=defaultdict(lambda:dict(base_planes=[],incremental_sources=[]))
    for p in base['planes']:uses[p['attribute_rom_offset']]['base_planes'].append(p['id'])
    for p in sources:uses[p['attribute_rom_offset']]['incremental_sources'].append(p['id'])
    result=[]
    for e in read(root/'art/library/original-classification.json')['entries']:
        if e['category']!='map_attributes':continue
        if e['rom_offset'] not in uses:raise ValueError('uncovered classified attribute resource')
        result.append(dict(resource_id=e['id'],rom_offset=e['rom_offset'],**uses.pop(e['rom_offset'])))
    if uses:raise ValueError('unclassified attribute source')
    return sorted(result,key=lambda e:e['rom_offset'])


def build(root, rom, src):
    from unicorn import UC_HOOK_CODE
    original=read(root/'art/library/original-investigation.json')
    if sha(rom)!=original['rom_sha256']:raise ValueError('wrong ROM')
    scenes={s['scene_id']:s for s in resolve_scenes(rom)};probe=MapProbe(rom);p=probe.p;sources=[];states=[];prefills={};active=[False]
    def prefill(cpu,address,size,unused):
        if not active[0]:return
        pointer=cpu.reg_read(p.regs[0])
        if not p.allocations or p.allocations[-1][0]!=pointer:raise ValueError('allocator hook ordering changed')
        length=p.allocations[-1][1];blob=b'\xA5'*length;cpu.mem_write(pointer,blob)
        if bytes(cpu.mem_read(pointer,length))!=blob:raise ValueError('allocator prefill failed')
        prefills[pointer]=length
    p.cpu.hook_add(UC_HOOK_CODE,prefill,begin=0x8000450,end=0x8000450)
    for scene in scenes.values():
        if scene['kind']!='partial_update':continue
        p.cpu.mem_write(CONTEXT,bytes(0x2000));p.cursor=0x2100000;p.allocations.clear();p.allocation_requests.clear();p.transfers.clear();p.palettes.clear();probe.reservations.clear();prefills.clear();active[0]=True
        try:
            for update in scene['updates']:p.call(0x801E3F0,[CONTEXT,0x8000000+update['layout_offset'],0,0])
        finally:active[0]=False
        layers=[l for u in scene['updates'] for l in parse_layout(rom,u['layout_offset'])];slots=defaultdict(int)
        for ordinal,layer in enumerate(layers):
            slot=slots[layer['name']];slots[layer['name']]+=1
            if layer['name'] not in ('BG0','BG1') or len(layer['attributes'])!=1:raise ValueError('unhandled incremental attribute layout')
            a=layer['attributes'][0];w,h=a['width'],a['height'];raw=materialize(a)
            pointer=p.words(CONTEXT+0xC68+(0x114 if layer['name']=='BG0' else 0x84)+slot*4,1)[0]
            actual=bytes(p.cpu.mem_read(pointer,len(raw)))
            if actual!=raw or prefills.get(pointer)!=len(raw):raise ValueError('nonzero-prefilled native source decode mismatch')
            storage=storage_values(raw,w,h);ident=f'update.{scene["scene_id"]:03d}.{layer["name"]}.{slot}';relative='incremental-attributes/'+ident;directory=src/relative;directory.mkdir(parents=True,exist_ok=True)
            for name,blob in [('source-decoded.bin',a['data']),('native-packed.bin',actual),('storage-values.bin',storage)]:(directory/name).write_bytes(blob)
            colors=np.array(COLORS,dtype=np.uint8)[np.frombuffer(storage,dtype=np.uint8).reshape(h,w)].repeat(8,axis=0).repeat(8,axis=1);Image.fromarray(colors,'RGB').save(directory/'storage-values.png')
            sources.append(dict(id=ident,scene_id=scene['scene_id'],layer=layer['name'],slot=slot,layer_ordinal=ordinal,attribute_rom_offset=a['rom_offset'],attribute_tag=a['tag'],width=w,height=h,
                source_decoded_hex=a['data'].hex(),source_decoded_sha256=sha(a['data']),packed_hex=raw.hex(),native_decoded_sha256=sha(actual),
                implicit_last_zero=a['implicit_last_zero'],prefill_byte=165,prefill_length=prefills[pointer],prefill_verified=True,storage_histogram=histogram(storage),directory=relative,image=relative+'/storage-values.png'))
    print(f'INCREMENTAL_ATTRIBUTES: verified {len(sources)} nonzero-prefilled sources',flush=True)
    base_index={(q['scene_id'],q['layer'],q['slot']):q for q in read(root/'art/library/map-attributes.json')['planes']}
    for state in read(root/'art/library/scene-states.json')['states']:
        scene=scenes[state['base_selector_id']];layers=parse_layout(rom,scene['layout_offset']);pointers,dimensions,reservations=probe.prepare(rom,scene,layers)
        auxiliary=scenes[state['auxiliary_selector_id']]
        for update in auxiliary['updates']:p.call(0x801E3F0,[CONTEXT,0x8000000+update['layout_offset'],0,0])
        x,y=state['destination_tile_xy'];p.call(0x801E418,[CONTEXT,state['source_slot'],x,y]);planes=[]
        for layer in state['layers']:
            if len(layer['attributes'])!=1:raise ValueError('unhandled patch state attributes')
            name=layer['name'];w,h=layer['width'],layer['height'];a=layer['attributes'][0]
            before=bytes.fromhex(base_index[(state['base_selector_id'],name,0)]['packed_hex']);pointer=pointers[name][0];after=bytes(p.cpu.mem_read(pointer,len(before)))
            expected=(src/state['directory']/a['file']).read_bytes()
            if after!=expected or sha(after)!=a['sha256']:raise ValueError('native full patch state differs from archived destination')
            source=next((s for s in sources if s['scene_id']==state['auxiliary_selector_id'] and s['layer']==name and s['slot']==state['source_slot']),None)
            modeled=patch_rectangle(before,(w+1)//2,h,bytes.fromhex(source['packed_hex']),source['width']//2,source['height'],x//2,y,1) if source else before
            if after!=modeled:raise ValueError('independent rectangular patch model mismatch')
            queries,swaps=probe.bg0(pointer,w,h) if name=='BG0' else probe.bg1(pointer,w,h)
            if queries!=query_values(after,w,h,name):raise ValueError('native post-patch reader mismatch')
            before_queries=query_values(before,w,h,name);old_values=storage_values(before,w,h);new_values=storage_values(after,w,h)
            relative='incremental-attributes/'+state['id']+'.'+name;directory=src/relative;directory.mkdir(parents=True,exist_ok=True)
            image=Image.open(src/state['directory']/(name+'.png')).convert('RGBA');save_images(directory,image,new_values,queries,w,h)
            # A separate categorical mask marks changes, including queries returning 0xFF.
            mask=np.zeros((h,w,4),dtype=np.uint8);mask[np.frombuffer(before_queries,dtype=np.uint8).reshape(h,w)!=np.frombuffer(queries,dtype=np.uint8).reshape(h,w)]=(255,0,190,170)
            image.alpha_composite(Image.fromarray(mask.repeat(8,axis=0).repeat(8,axis=1),'RGBA'));image.save(directory/'query-changes.png')
            for filename,blob in [('before-packed.bin',before),('after-packed.bin',after),('before-query-values.bin',before_queries),('after-query-values.bin',queries)]:(directory/filename).write_bytes(blob)
            planes.append(dict(layer=name,width=w,height=h,source_id=source['id'] if source else None,before_packed_hex=before.hex(),after_packed_hex=after.hex(),native_packed_sha256=sha(after),
                native_query_sha256=sha(queries),before_query_sha256=sha(before_queries),storage_changes=changes(old_values,new_values,w),query_changes=changes(before_queries,queries,w),
                bg1_swap_calls_suppressed=swaps,directory=relative,image=relative+'/query-changes.png',query_image=relative+'/native-query-overlay.png',storage_image=relative+'/storage-values.png',layer_image=relative+'/layer.png'))
        states.append(dict(id=state['id'],base_selector_id=state['base_selector_id'],auxiliary_selector_id=state['auxiliary_selector_id'],source_slot=state['source_slot'],destination_tile_xy=[x,y],
            default_state=False,activation='requires_script_state_review',reservation_overrides=reservations,planes=planes))
        if len(states)%5==0:print(f'INCREMENTAL_ATTRIBUTES: {len(states)} / 47 patch states',flush=True)
    data=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in ('original-classification.json','original-investigation.json','map-attributes.json','scene-states.json')},
        contract=contract(),sources=sources,states=states,coverage=coverage(root,sources));data['summary']=summarize(data);return data


def contract():return dict(native_aux_loader=0x801E3F0,native_patch_apply=0x801E418,aux_context_offset=0xC68,nonzero_prefill=165,high_nibble_first=True,
    mode='fresh_base_plus_one_patch',source_preview='categorical_attributes_only',bg0_dynamic_flag=0,bg1_mode='inverse_coordinate_fixture_with_swap_isolated',
    original_palette_invented=False,role_dependent_walkability_verified=False,cumulative_event_execution_verified=False,runtime_activation_verified=False,demo_changed=False)


def summarize(data):
    planes=[p for s in data['states'] for p in s['planes']]
    return dict(incremental_scenes=len({p['scene_id'] for p in data['sources']}),incremental_sources=len(data['sources']),source_layers=dict(sorted(Counter(p['layer'] for p in data['sources']).items())),
        materialized_tail_sources=sum(p['implicit_last_zero'] for p in data['sources']),coverage_resources=len(data['coverage']),base_only_resources=sum(bool(c['base_planes']) and not c['incremental_sources'] for c in data['coverage']),
        incremental_only_resources=sum(bool(c['incremental_sources']) and not c['base_planes'] for c in data['coverage']),patch_states=len(data['states']),state_planes=len(planes),native_post_patch_queries=sum(p['width']*p['height'] for p in planes),
        storage_changed_cells=sum(p['storage_changes']['cells'] for p in planes),query_changed_cells=sum(p['query_changes']['cells'] for p in planes),unchanged_attribute_planes=sum(not p['storage_changes']['cells'] for p in planes))


def validate(root, data):
    if data['schema_version']!=1 or data['contract']!=contract():raise ValueError('unsupported incremental attribute scope')
    if set(data['source_hashes'])!={'original-classification.json','original-investigation.json','map-attributes.json','scene-states.json'}:raise ValueError('incomplete dependency identity')
    for name,value in data['source_hashes'].items():
        if value!=digest(root/'art/library'/name):raise ValueError('stale incremental attribute dependency')
    original=read(root/'art/library/original-investigation.json');expected={}
    if data['rom_sha256']!=original['rom_sha256']:raise ValueError('wrong ROM identity')
    for scene in original['partial_scenes']:
        for layer in scene['layers']:
            for a in layer['attributes']:expected[(scene['selector_id'],layer['name'],layer['empty_context_buffer_slot'])]=a
    if len(data['sources'])!=len(expected):raise ValueError('incomplete incremental source coverage')
    source_lookup={};seen=set()
    for s in data['sources']:
        key=(s['scene_id'],s['layer'],s['slot']);a=expected.get(key)
        if key in seen or a is None:raise ValueError('duplicate or unknown source')
        seen.add(key);source_lookup[s['id']]=s;raw=bytes.fromhex(s['source_decoded_hex']);packed=bytes.fromhex(s['packed_hex']);w,h=s['width'],s['height']
        if s['id']!=f'update.{s["scene_id"]:03d}.{s["layer"]}.{s["slot"]}':raise ValueError('wrong stable source identity')
        if s['attribute_rom_offset']!=a['rom_offset'] or (w,h)!=(a['width'],a['height']) or s['attribute_tag']!=a['tag'] or s['implicit_last_zero']!=a['implicit_last_zero']:raise ValueError('source provenance mismatch')
        if sha(raw)!=a['sha256'] or s['source_decoded_sha256']!=sha(raw) or packed!=raw+bytes(int(s['implicit_last_zero'])) or len(packed)!=((w+1)//2)*h:raise ValueError('source padding or decoded hash mismatch')
        if not s['prefill_verified'] or s['prefill_byte']!=165 or s['prefill_length']!=len(packed) or s['native_decoded_sha256']!=sha(packed):raise ValueError('missing native nonzero-prefill evidence')
        if s['storage_histogram']!=histogram(storage_values(packed,w,h)):raise ValueError('source histogram mismatch')
    originals={s['id']:s for s in read(root/'art/library/scene-states.json')['states']};base={(p['scene_id'],p['layer']):p for p in read(root/'art/library/map-attributes.json')['planes'] if p['slot']==0};state_ids=set()
    for s in data['states']:
        original_state=originals.get(s['id'])
        if s['id'] in state_ids or original_state is None:raise ValueError('duplicate or unknown state')
        state_ids.add(s['id'])
        for key in ('base_selector_id','auxiliary_selector_id','source_slot','destination_tile_xy','default_state','activation'):
            if s[key]!=original_state[key]:raise ValueError('unverified patch recipe activation')
        if [p['layer'] for p in s['planes']]!=[p['name'] for p in original_state['layers']]:raise ValueError('incomplete state plane coverage')
        for p,layer in zip(s['planes'],original_state['layers']):
            w,h=p['width'],p['height'];before=bytes.fromhex(p['before_packed_hex']);after=bytes.fromhex(p['after_packed_hex']);b=base[(s['base_selector_id'],p['layer'])]
            if (w,h)!=(layer['width'],layer['height']) or before.hex()!=b['packed_hex']:raise ValueError('wrong before-state geometry or bytes')
            source=source_lookup.get(p['source_id']);x,y=s['destination_tile_xy']
            matching=[q for q in data['sources'] if (q['scene_id'],q['layer'],q['slot'])==(s['auxiliary_selector_id'],p['layer'],s['source_slot'])]
            if (source is None)!=(not matching) or (source and matching!=[source]):raise ValueError('wrong patch source binding')
            model=patch_rectangle(before,(w+1)//2,h,bytes.fromhex(source['packed_hex']),source['width']//2,source['height'],x//2,y,1) if source else before
            if after!=model or sha(after)!=layer['attributes'][0]['sha256'] or p['native_packed_sha256']!=sha(after):raise ValueError('post-patch native bytes mismatch')
            old_q=query_values(before,w,h,p['layer']);new_q=query_values(after,w,h,p['layer'])
            if p['native_query_sha256']!=sha(new_q) or p['before_query_sha256']!=sha(old_q):raise ValueError('post-patch native query mismatch')
            if p['storage_changes']!=changes(storage_values(before,w,h),storage_values(after,w,h),w) or p['query_changes']!=changes(old_q,new_q,w):raise ValueError('patch change accounting mismatch')
            if p['bg1_swap_calls_suppressed']!=(sum(v!=0 for v in new_q) if p['layer']=='BG1' else 0):raise ValueError('BG1 isolation evidence mismatch')
    if state_ids!=set(originals) or data['coverage']!=coverage(root,data['sources']) or data['summary']!=summarize(data):raise ValueError('incomplete coverage ledger or summary')


def report(data):
    s=data['summary'];return f'''# 增量地图属性与单补丁变化

原辅助装载器 0x0801E3F0 覆盖 {s['incremental_scenes']} 个增量入口、{s['incremental_sources']} 个属性源（BG0 {s['source_layers']['BG0']}、BG1 {s['source_layers']['BG1']}）。所有目标缓冲区先预填 0xA5 并回读，再执行原装载，结果与独立解析逐字节一致。

场景 15 的两个属性流各独立解码 7 字节，原装载得到 8 字节，最后一字节确实被原代码写为零。原始 7 字节、原生 8 字节及预填证据分别保留；不根据这一现象推断所有格式的补齐规则。

对 {s['patch_states']} 个脚本单补丁配方重新装载基础布局，执行原辅助装载与 0x0801E418，核对全部目的属性。{s['state_planes']} 个补丁后平面共执行 {s['native_post_patch_queries']} 次原属性读取。存储值变化 {s['storage_changed_cells']} 格，原查询变化 {s['query_changed_cells']} 格；{s['unchanged_attribute_planes']} 个平面的属性未变化，仍保留记录。

原查询的前后比较使用同一静态 BG0 输入或 BG1 反向坐标夹具；BG1 层交换请求被捕获隔离。基础读取模型与边界详见 [MAP-ATTRIBUTES.md](MAP-ATTRIBUTES.md)。图片中的洋红色只标记查询值变化，不表示可通行或阻挡。

## 覆盖与限制

- 物理偏移台账覆盖当前分类的全部 {s['coverage_resources']} 个 ATTR/ATTS：基础资源 {s['base_only_resources']} 个，增量资源 {s['incremental_only_resources']} 个，保留基础场景多次引用。
- 增量源预览仅使用分类色，不虚构继承的原色板和图块。
- 每种状态都是重新加载基础地图后仅打一次补丁。未验证累计事件、剧情触发、默认状态、角色通行或动态占用，Demo 未改变。
- 文件夹 `incremental-attributes/` 保存源解码、非零预填后的原生 packed、存储值、补丁前后字节、原查询和变化叠图。

机器台账：[incremental-attributes.json](incremental-attributes.json)。
'''


def preview(src,data):
    target=src/'incremental-attributes';target.mkdir(parents=True,exist_ok=True);cards=[]
    from html import escape
    for s in data['sources']:
        cards.append(f'<article data-search="{escape(s["id"])}"><h3>{escape(s["id"])}</h3><p>{s["width"]}×{s["height"]} · ROM {s["attribute_rom_offset"]:08X} · 原生预填核对通过</p><img loading="lazy" src="../{s["image"]}"></article>')
    for state in data['states']:
        for p in state['planes']:
            label=state['id']+'.'+p['layer'];cards.append(f'<article data-search="{escape(label)}"><h3>{escape(label)}</h3><p>存储变化 {p["storage_changes"]["cells"]} 格 · 原查询变化 {p["query_changes"]["cells"]} 格 · 单补丁非默认状态</p>'+''.join(f'<figure><figcaption>{title}</figcaption><img loading="lazy" src="../{p[key]}"></figure>' for title,key in [('原图层','layer_image'),('存储分类色','storage_image'),('原查询叠图','query_image'),('查询变化（洋红）','image')])+'</article>')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>增量属性核对</title><style>body{background:#161a22;color:#e1e5ed;font:15px sans-serif;margin:24px}a{color:#a9d4ff}article{border-top:1px solid #566;padding:12px}img{max-width:100%;image-rendering:pixelated}figure{display:inline-block;vertical-align:top;max-width:46%;margin:1%}input{padding:8px;width:360px}</style><h1>增量属性与单补丁变化</h1><p><a href="../index.html">返回素材库</a> · 分类色不代表通行规则；每个状态只含一次补丁，未验证剧情激活。</p><input id="search" placeholder="按 aux 编号、base 编号、BG0/BG1 搜索"><p id="count"></p>'+''.join(cards)+'<script>const cards=[...document.querySelectorAll("article")],input=document.getElementById("search");function filter(){const q=input.value.trim().toLowerCase();let n=0;for(const c of cards){c.hidden=!c.dataset.search.toLowerCase().includes(q);n+=!c.hidden}document.getElementById("count").textContent=`${n} / ${cards.length} 项`}input.addEventListener("input",filter);filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and (args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/incremental-attributes.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('INCREMENTAL-ATTRIBUTES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale incremental attribute report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('INCREMENTAL-ATTRIBUTES.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('INCREMENTAL_ATTRIBUTES: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
