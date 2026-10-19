#!/usr/bin/env python3
"""Inventory original BG1/BG10 swaps, native stores and controlled transitions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
try:
    from .catalog_map_attributes import CONTEXT, sha, nibble
    from .catalog_people_ui import read,digest
    from .assemble_rotdd import resolve_scenes,parse_layout,load_banks,render_layer
    from .extract_rotdd import chunk
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_map_attributes import CONTEXT, sha, nibble
    from catalog_people_ui import read,digest
    from assemble_rotdd import resolve_scenes,parse_layout,load_banks,render_layer
    from extract_rotdd import chunk
    from investigate_original_gaps import LoaderProbe

DEPENDENCIES=('original-investigation.json','map-attributes.json')
SEQUENCE=[0,1,1,2,0,15,15,3]
TRACE=struct.Struct('<BIHIB') # buffer 0/1, cell index, stored u16, original PC, width


def exchange(a,b,raw,w,h,value):
    if len(a)!=w*h*2 or len(b)!=len(a) or len(raw)<((w+1)//2)*h:raise ValueError('incompatible exchange geometry')
    a=bytearray(a);b=bytearray(b);trace=bytearray();matched=changed=0
    for y in range(h):
        for x in range(w):
            byte=raw[y*(w//2)+x//2];v=(byte&15) if x&1 else byte>>4
            if v!=value&255:continue
            i=y*w+x;old_a=int.from_bytes(a[i*2:i*2+2],'little');old_b=int.from_bytes(b[i*2:i*2+2],'little')
            matched+=1;changed+=old_a!=old_b;a[i*2:i*2+2]=old_b.to_bytes(2,'little');b[i*2:i*2+2]=old_a.to_bytes(2,'little')
            trace.extend(TRACE.pack(0,i,old_b,0x801FA48,2));trace.extend(TRACE.pack(1,i,old_a,0x801FA4A,2))
    return bytes(a),bytes(b),bytes(trace),matched,changed


def transitions(old,new):return [] if old==new else ([old] if old else [])+([new] if new else [])


class ExchangeProbe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.reserve={1:1};self.p=LoaderProbe(rom,reserve_sizes=self.reserve);self.ranges=[];self.trace=bytearray();self.calls=[]
        def store(cpu,access,address,size,value,unused):
            for buffer,(start,length) in enumerate(self.ranges):
                if start<=address<start+length:
                    if (address-start)%2 or size!=2 or address+size>start+length:raise ValueError('unexpected map store geometry')
                    self.trace.extend(TRACE.pack(buffer,(address-start)//2,value,cpu.reg_read(self.p.pc),size));break
        def call(cpu,address,size,unused):self.calls.append(cpu.reg_read(self.p.regs[1]))
        self.p.cpu.hook_add(UC_HOOK_MEM_WRITE,store);self.p.cpu.hook_add(UC_HOOK_CODE,call,begin=0x801F984,end=0x801F984)

    def reset(self):
        p=self.p;self.ranges=[];p.cpu.mem_write(CONTEXT,bytes(0x2000));p.cursor=0x2100000;p.allocations.clear();p.allocation_requests.clear();p.transfers.clear();p.palettes.clear();self.reserve.clear()

    def track(self,a,b,length):self.ranges=[(a,length),(b,length)]

    def run(self,address,args):
        self.trace.clear();self.calls.clear();self.p.call(address,args);return bytes(self.trace),list(self.calls)


def fixtures():
    result=[]
    for w,h in ((12,8),(13,8),(99,4)):
        maps=[struct.pack('<'+'H'*(w*h),*(0x1000*(j+1)+i for i in range(w*h))) for j in range(3)];other=struct.pack('<'+'H'*(w*h),*(0x8000+i for i in range(w*h)));raw=bytes((i*37+0xA5)&255 for i in range(((w+1)//2)*h))
        result.append(dict(id=f'{w}x{h}',width=w,height=h,maps_hex=[b.hex() for b in maps],other_hex=other.hex(),packed_hex=raw.hex()))
    return result


def synthetic(probe,src):
    p=probe.p;maps=[0x2200000,0x2280000,0x2300000];other=0x2400000;attrs=0x2600000;cases=[];steps=[];target=src/'layer-exchange/synthetic';target.mkdir(parents=True,exist_ok=True)
    for f in fixtures():
        w,h=f['width'],f['height'];initial=[bytes.fromhex(v) for v in f['maps_hex']];second=bytes.fromhex(f['other_hex']);raw=bytes.fromhex(f['packed_hex'])
        for slot in range(3):
            def prepare():
                probe.reset();p.cpu.mem_write(CONTEXT+0xB90,struct.pack('<I',2));p.cpu.mem_write(CONTEXT+0xC3C,struct.pack('<II',w*8,h*8));p.cpu.mem_write(CONTEXT+0xBCC,struct.pack('<I',attrs));p.cpu.mem_write(CONTEXT+0xBB8,struct.pack('<III',*maps));p.cpu.mem_write(CONTEXT+0xBC4,struct.pack('<I',other));p.cpu.mem_write(CONTEXT+0xE24,struct.pack('<I',slot));p.cpu.mem_write(attrs,raw)
                for address,blob in zip(maps,initial):p.cpu.mem_write(address,blob)
                p.cpu.mem_write(other,second);probe.track(maps[slot],other,len(second))
            def verify(a,b):
                if bytes(p.cpu.mem_read(other,len(b)))!=b:raise ValueError('synthetic other map mismatch')
                for j,address in enumerate(maps):
                    if bytes(p.cpu.mem_read(address,len(a)))!=(a if j==slot else initial[j]):raise ValueError('synthetic selected/unselected map mismatch')
            for value in range(16):
                prepare();a,b,expected,matched,changed=exchange(initial[slot],second,raw,w,h,value);trace,calls=probe.run(0x801F984,[CONTEXT,value]);verify(a,b)
                if trace!=expected or calls!=[value]:raise ValueError('synthetic original store trace mismatch')
                second_trace,_=probe.run(0x801F984,[CONTEXT,value]);verify(initial[slot],second)
                if second_trace!=exchange(a,b,raw,w,h,value)[2]:raise ValueError('synthetic restoration trace mismatch')
                filename=f'{f["id"]}.s{slot}.v{value}.bin';(target/filename).write_bytes(trace)
                cases.append(dict(fixture=f['id'],slot=slot,value=value,matched_cells=matched,changed_cells=changed,after_a_sha256=sha(a),after_b_sha256=sha(b),trace_sha256=sha(trace),trace_file='layer-exchange/synthetic/'+filename,double_call_restores=True,inactive_slots_unchanged=True))
            prepare();a,b=initial[slot],second;last=0;values=[nibble(raw,i) for i in range(w*h)]
            for step,value in enumerate(SEQUENCE):
                i=values.index(value);x,y=i%w,i//w;wanted=transitions(last,value);expected=bytearray()
                for v in wanted:
                    a,b,trace,_,_=exchange(a,b,raw,w,h,v);expected.extend(trace)
                trace,calls=probe.run(0x801F8EC,[CONTEXT,((x-1)*8)&0xffffffff,(y+1)*8]);verify(a,b)
                if trace!=bytes(expected) or calls!=wanted or p.cpu.mem_read(CONTEXT+0xE0C,1)[0]!=value:raise ValueError('native controller transition mismatch')
                filename=f'{f["id"]}.s{slot}.step{step}.bin';(target/filename).write_bytes(trace)
                steps.append(dict(fixture=f['id'],slot=slot,step=step,old=last,new=value,coordinate_fixture=[(x-1)*8,(y+1)*8],swap_values=calls,after_a_sha256=sha(a),after_b_sha256=sha(b),trace_sha256=sha(trace),trace_file='layer-exchange/synthetic/'+filename));last=value
    return dict(fixtures=fixtures(),direct_cases=cases,transitions=steps)


def build(root,rom,src):
    base=read(root/'art/library/map-attributes.json')
    if sha(rom)!=base['rom_sha256']:raise ValueError('wrong ROM')
    probe=ExchangeProbe(rom);tests=synthetic(probe,src);p=probe.p;inventory=[];scenes=[]
    for scene in resolve_scenes(rom):
        if scene['kind']!='base_scene':continue
        layers=parse_layout(rom,scene['layout_offset']);probe.reset()
        for l in layers:
            for a in l['attributes']:
                requested=a['width']*a['height']//2;probe.reserve[requested]=max(probe.reserve.get(requested,0),len(a['data'])+int(a['implicit_last_zero']))
        p.call(0x801E200,[CONTEXT,0x8000000+scene['layout_offset'],CONTEXT+0xB48,0]);pa,_,_,pb=p.words(CONTEXT+0xBB8,4);status=p.words(CONTEXT+0xB90,1)[0];slot=p.words(CONTEXT+0xE24,1)[0]
        inventory.append(dict(scene_id=scene['scene_id'],bg1_status=status,original_other_buffer_present=bool(pb),active_slot=slot,bg10_layers=sum(l['name']=='BG10' for l in layers)))
        if not pb:
            if any(l['name']=='BG10' for l in layers):raise ValueError('BG10 lacks native other buffer')
            continue
        first=next(l for l in layers if l['name']=='BG1');other=next(l for l in layers if l['name']=='BG10');w,h=first['width'],first['height'];a,b=first['data'],other['data'];attr=first['attributes'][0];raw=attr['data']+bytes(int(attr['implicit_last_zero']))
        if (w,h)!=(other['width'],other['height']) or status!=2 or slot!=0:raise ValueError('unexpected original exchange pairing')
        if bytes(p.cpu.mem_read(pa,len(a)))!=a or bytes(p.cpu.mem_read(pb,len(b)))!=b or bytes(p.cpu.mem_read(p.words(CONTEXT+0xBCC,1)[0],len(raw)))!=raw:raise ValueError('native original source pairing differs')
        relative=f'layer-exchange/scene.{scene["scene_id"]:03d}';directory=src/relative;directory.mkdir(parents=True,exist_ok=True);vram,known,_=load_banks(rom,scene['banks']);_,palette,_=chunk(rom,scene['palette_offset'])
        for name,blob in [('BG1-before.bin',a),('BG10-before.bin',b),('attributes.bin',raw),('palette.bin',palette)]:(directory/name).write_bytes(blob)
        def image(blob,path):
            result,missing=render_layer(vram,known,palette,blob,w,h)
            if missing:raise ValueError('exchange image references unknown tiles')
            result.save(src/path)
        image(a,relative+'/BG1-before.png');image(b,relative+'/BG10-before.png');cases=[];probe.track(pa,pb,len(a))
        for value in range(16):
            p.cpu.mem_write(pa,a);p.cpu.mem_write(pb,b);after_a,after_b,expected,matched,changed=exchange(a,b,raw,w,h,value);trace,calls=probe.run(0x801F984,[CONTEXT,value]);actual_a=bytes(p.cpu.mem_read(pa,len(a)));actual_b=bytes(p.cpu.mem_read(pb,len(b)))
            if actual_a!=after_a or actual_b!=after_b or trace!=expected or calls!=[value]:raise ValueError('native real-scene exchange mismatch')
            prefix=relative+f'/value-{value:02d}';image(actual_a,prefix+'-BG1.png');image(actual_b,prefix+'-BG10.png')
            for suffix,blob in [('-BG1.bin',actual_a),('-BG10.bin',actual_b),('-stores.bin',trace)]:(src/(prefix+suffix)).write_bytes(blob)
            cases.append(dict(value=value,matched_cells=matched,changed_cells=changed,write_count=len(trace)//TRACE.size,trace_sha256=sha(trace),after_a_sha256=sha(actual_a),after_b_sha256=sha(actual_b),prefix=prefix))
        scenes.append(dict(scene_id=scene['scene_id'],width=w,height=h,directory=relative,bg1_layer_rom_offset=first['rom_offset'],bg10_layer_rom_offset=other['rom_offset'],attribute_rom_offset=attr['rom_offset'],bg1_map_tag=first['map_tag'],bg10_map_tag=other['map_tag'],
            before_a_hex=a.hex(),before_b_hex=b.hex(),packed_hex=raw.hex(),before_a_sha256=sha(a),before_b_sha256=sha(b),attribute_sha256=sha(raw),native_original_pairing_byte_exact=True,exchange_row_stride_bytes=w//2,cases=cases))
        print(f'LAYER_EXCHANGE: {len(scenes)} paired scenes verified',flush=True)
    data=dict(schema_version=1,rom_sha256=sha(rom),source_hashes={n:digest(root/'art/library'/n) for n in DEPENDENCIES},contract=contract(),inventory=inventory,scenes=scenes,synthetic=tests);data['summary']=summarize(data);return data


def contract():return dict(native_loader=0x801E200,native_direct_exchange=0x801F984,native_controller=0x801F8EC,native_layout_flag=0,active_map_field=0xBB8,other_map_field=0xBC4,attribute_field=0xBCC,active_slot_field=0xE24,last_value_field=0xE0C,
    exchange_attribute_stride='floor(width_tiles/2) bytes per row',trace_record='<BIHIB: buffer0or1, cell_index, stored_u16, original_PC, store_width',
    direct_value_zero='controlled call; controller never calls zero',preview_mode='fresh_original_pair_per_direct_value',controller_coordinate_mode='inverse_query_fixture',
    original_default_variant_verified=False,role_coordinates_verified=False,occlusion_semantics_verified=False,walkability_verified=False,demo_changed=False)


def summarize(data):return dict(base_scenes_inspected=len(data['inventory']),original_paired_scenes=len(data['scenes']),direct_original_cases=sum(len(s['cases']) for s in data['scenes']),
    synthetic_direct_cases=len(data['synthetic']['direct_cases']),synthetic_sequential_steps=len(data['synthetic']['transitions']),original_matching_cells=sum(c['matched_cells'] for s in data['scenes'] for c in s['cases']),
    original_changed_cells=sum(c['changed_cells'] for s in data['scenes'] for c in s['cases']),original_store_records=sum(c['write_count'] for s in data['scenes'] for c in s['cases']),images=sum(2+2*len(s['cases']) for s in data['scenes']))


def validate(root,data):
    base=read(root/'art/library/map-attributes.json');original=read(root/'art/library/original-investigation.json')
    if data['schema_version']!=1 or data['contract']!=contract() or data['rom_sha256']!=base['rom_sha256']:raise ValueError('unsupported exchange identity or scope')
    if data['source_hashes']!={n:digest(root/'art/library'/n) for n in DEPENDENCIES}:raise ValueError('stale exchange dependencies')
    if len(data['inventory'])!=91 or {r['scene_id'] for r in data['inventory']}!={s['scene_id'] for s in base['scenes']}:raise ValueError('incomplete base inventory')
    expected={r['scene_id'] for r in data['inventory'] if r['original_other_buffer_present']}
    if len(data['scenes'])!=19 or len(expected)!=19 or {s['scene_id'] for s in data['scenes']}!=expected:raise ValueError('incomplete original pair coverage')
    planes={(p['scene_id'],p['layer'],p['slot']):p for p in base['planes']}
    for r in data['inventory']:
        if r['original_other_buffer_present']!=(r['bg10_layers']==1) or r['active_slot']!=0:raise ValueError('native BG10 availability mismatch')
        if r['original_other_buffer_present'] and r['bg1_status']!=2:raise ValueError('native layer status mismatch')
    for s in data['scenes']:
        w,h=s['width'],s['height'];a=bytes.fromhex(s['before_a_hex']);b=bytes.fromhex(s['before_b_hex']);raw=bytes.fromhex(s['packed_hex']);plane=planes[(s['scene_id'],'BG1',0)]
        if (w,h)!=(plane['width'],plane['height']) or raw.hex()!=plane['packed_hex'] or s['attribute_rom_offset']!=plane['attribute_rom_offset'] or s['bg1_layer_rom_offset']!=plane['layer_rom_offset']:raise ValueError('wrong paired plane provenance')
        if not s['native_original_pairing_byte_exact'] or s['before_a_sha256']!=sha(a) or sha(a)!=plane['tilemap_sha256'] or s['before_b_sha256']!=sha(b) or s['attribute_sha256']!=sha(raw) or s['exchange_row_stride_bytes']!=w//2:raise ValueError('wrong original buffer evidence')
        if [c['value'] for c in s['cases']]!=list(range(16)):raise ValueError('incomplete direct value coverage')
        for c in s['cases']:validate_case(c,a,b,raw,w,h)
    tests=data['synthetic']
    if tests['fixtures']!=fixtures():raise ValueError('wrong synthetic source fixtures')
    lookup={f['id']:f for f in fixtures()};case_keys=[]
    for c in tests['direct_cases']:
        f=lookup[c['fixture']];slot=c['slot'];case_keys.append((f['id'],slot,c['value']))
        validate_case(c,bytes.fromhex(f['maps_hex'][slot]),bytes.fromhex(f['other_hex']),bytes.fromhex(f['packed_hex']),f['width'],f['height'])
        if not c['double_call_restores'] or not c['inactive_slots_unchanged']:raise ValueError('incomplete restore/inactive-slot evidence')
    if case_keys!=[(f['id'],slot,v) for f in fixtures() for slot in range(3) for v in range(16)]:raise ValueError('incomplete synthetic direct coverage')
    steps=iter(tests['transitions'])
    for f in fixtures():
        w,h=f['width'],f['height'];raw=bytes.fromhex(f['packed_hex']);values=[nibble(raw,i) for i in range(w*h)]
        for slot in range(3):
            a=bytes.fromhex(f['maps_hex'][slot]);b=bytes.fromhex(f['other_hex']);old=0
            for step,new in enumerate(SEQUENCE):
                c=next(steps,None);i=values.index(new);expected_calls=transitions(old,new);trace=bytearray()
                if c is None or (c['fixture'],c['slot'],c['step'],c['old'],c['new'])!=(f['id'],slot,step,old,new) or c['coordinate_fixture']!=[((i%w-1)*8),(i//w+1)*8] or c['swap_values']!=expected_calls:raise ValueError('wrong sequential controller recipe')
                for v in expected_calls:
                    a,b,t,_,_=exchange(a,b,raw,w,h,v);trace.extend(t)
                if (c['after_a_sha256'],c['after_b_sha256'],c['trace_sha256'])!=(sha(a),sha(b),sha(trace)):raise ValueError('wrong sequential native effect')
                old=new
    if next(steps,None) is not None or data['summary']!=summarize(data):raise ValueError('stale exchange summary or excess transitions')


def validate_case(c,a,b,raw,w,h):
    after_a,after_b,trace,matched,changed=exchange(a,b,raw,w,h,c['value'])
    if (c['after_a_sha256'],c['after_b_sha256'],c['trace_sha256'],c['matched_cells'],c['changed_cells'])!=(sha(after_a),sha(after_b),sha(trace),matched,changed):raise ValueError('native exchange effect/trace mismatch')
    if 'write_count' in c and c['write_count']!=len(trace)//TRACE.size:raise ValueError('wrong native store count')


def report(data):
    s=data['summary'];return f'''# 原 BG1 / BG10 图块缓冲区交换

逐场景原装载检查 {s['base_scenes_inspected']} 个基础入口，其中 {s['original_paired_scenes']} 个提供 BG10 对应的第二图块缓冲区。原 BB8 第 0 槽与解析 BG1、原 BC4 与解析 BG10 均逐字节一致；保存两张原图和全部原图块项。本批这 19 张地图宽度均为偶数，奇数行跨度差异由合成夹具验证。

## 原交换与控制器

- 0x0801F984 对匹配属性的每个图形格交换两个 u16 地图项；图块编号、翻转和色板位一起交换。源属性行跨度是 floor(width/2) 字节，高位先行，保留奇数宽度与查询/存储模型的差别。
- 19 张地图各直接调用 0–15，共 {s['direct_original_cases']} 例。总匹配 {s['original_matching_cells']} 格，实际改变图块 {s['original_changed_cells']} 格，{s['original_store_records']} 次原生半字写入逐条与独立模型比较。仅出现原写入 PC 0x0801FA48、0x0801FA4A，原始轨迹保存为二进制。
- 值 0 是直接函数的受控调用。原控制器 0x0801F8EC 在值不变时无交换；变化时先交换非零旧值，再交换非零新值，最后更新 context+0xE0C，从不主动调用零值。
- 12×8、13×8、99×4 三种几何、三个活动槽、全部 16 值，共 {s['synthetic_direct_cases']} 例；核对同值两次恢复、未选槽不变、每条写入。连续序列 0,1,1,2,0,15,15,3 共 {s['synthetic_sequential_steps']} 步，实际执行控制器及内部交换，核对完整累计图块结果。

## 查看与范围

`layer-exchange/index.html` 提供 {s['images']} 张按原色板和图块库重新渲染的 BG1/BG10 原图及交换后图。每个直接值都从原缓冲区重新开始；不会自动设为剧情默认状态。

这些是实际原代码的图块交换证据，尚未证明真实角色坐标、遮挡效果、镜头行为或通行规则。逆坐标输入是隔离夹具，未修改 Demo。

机器数据：[layer-exchange.json](layer-exchange.json)。每条轨迹是重复的 little-endian `<BIHIB`：目标缓冲区 0/1、图形格线性编号、写入 u16、原 PC、写入宽度。
'''


def preview(src,data):
    target=src/'layer-exchange';target.mkdir(parents=True,exist_ok=True);cards=[]
    for s in data['scenes']:
        images=''.join(f'<figure><figcaption>原 {name}</figcaption><img loading="lazy" src="../{s["directory"]}/{name}-before.png"></figure>' for name in ('BG1','BG10'));cases=[]
        for c in s['cases']:
            cases.append(f'<details><summary>值 {c["value"]}：匹配 {c["matched_cells"]} 格，图块变化 {c["changed_cells"]} 格</summary>'+''.join(f'<figure><figcaption>交换后 {name}</figcaption><img loading="lazy" src="../{c["prefix"]}-{name}.png"></figure>' for name in ('BG1','BG10'))+'</details>')
        cards.append(f'<article data-scene="{s["scene_id"]}"><h2>场景 {s["scene_id"]:03d} · {s["width"]}×{s["height"]}</h2>{images}'+''.join(cases)+'</article>')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原图层交换核对</title><style>body{font:15px sans-serif;background:#171b22;color:#e0e6ef;margin:24px}a{color:#a9d3ff}article{border-top:1px solid #567;padding:12px}figure{display:inline-block;vertical-align:top;max-width:47%;margin:1%}img{max-width:100%;image-rendering:pixelated}summary{cursor:pointer;padding:8px}</style><h1>原 BG1 / BG10 图块交换</h1><p><a href="../index.html">返回素材库</a> · 每个值从原图重新开始；非默认剧情状态。值 0 为直接受控调用，原控制器不调用零值。尚未验证角色遮挡或通行语义。</p><label>场景编号 <input id="scene" type="search" placeholder="例如 0、004"></label><p id="count"></p>'+''.join(cards)+'<script>const cards=[...document.querySelectorAll("article")],input=document.getElementById("scene");function filter(){const q=input.value.trim();let n=0;for(const c of cards){c.hidden=q!==""&&Number(c.dataset.scene)!==Number(q);n+=!c.hidden}document.getElementById("count").textContent=`${n} / ${cards.length} 张地图`}input.addEventListener("input",filter);filter();</script></html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/layer-exchange.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('LAYER-EXCHANGE.md').read_text(encoding='utf-8')!=text:raise ValueError('stale exchange report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('LAYER-EXCHANGE.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('LAYER_EXCHANGE: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
