#!/usr/bin/env python3
"""Inventory base-map attribute planes and verify their native readers."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import struct
import numpy as np
from PIL import Image
try:
    from .assemble_rotdd import resolve_scenes,parse_layout,load_banks,render_layer,SELECTOR_HASH
    from .extract_rotdd import chunk
    from .investigate_original_gaps import LoaderProbe
    from .catalog_text_pool import native_call
    from .catalog_people_ui import read,digest
except ImportError:
    from assemble_rotdd import resolve_scenes,parse_layout,load_banks,render_layer,SELECTOR_HASH
    from extract_rotdd import chunk
    from investigate_original_gaps import LoaderProbe
    from catalog_text_pool import native_call
    from catalog_people_ui import read,digest

COLORS=[(132,180,226),(225,176,117),(151,203,161),(199,169,221),(233,193,140),(141,207,206),(223,151,175),(185,202,129),
        (152,165,217),(218,191,215),(176,197,207),(213,171,144),(185,170,204),(209,211,158),(161,190,174),(220,168,194)]
INVALID_COLOR=(65,65,65)
CONTEXT=0x2000000

def sha(raw):return hashlib.sha256(raw).hexdigest()
def histogram(raw):return dict(sorted(Counter(str(v) for v in raw).items(),key=lambda kv:int(kv[0])))
def nibble(raw,index):return raw[index//2]&15 if index&1 else raw[index//2]>>4
def storage_values(raw,width,height):return bytes(nibble(raw,y*((width+1)&~1)+x) for y in range(height) for x in range(width))

def bg0_value(raw,width,height,x,y,dynamic=0,grid_value=0):
    if x<0 or x>width*8-24 or y<=15 or y>height*8-16:return 255
    if dynamic and grid_value==255:return 255
    return nibble(raw,(y//8)*((width+1)&~1)+x//8)

def query_values(raw,width,height,layer):
    if layer=='BG0':return bytes(bg0_value(raw,width,height,x*8,y*8) for y in range(height) for x in range(width))
    if layer=='BG1':return bytes(nibble(raw,y*width+x) for y in range(height) for x in range(width))
    raise ValueError('unverified attribute reader')

def boundary_specs():
    result=[]
    for x in (-1,0,7,8,15,16,72,73,95,96):
        for y in (-1,0,15,16,17,23,24,64,65,80):
            for flag in (0,1):result.append(dict(x=x,y=y,dynamic_flag=flag,grid_value=0))
    for cell in (0,1,254,255):
        for flag in (0,1):result.append(dict(x=0,y=16,dynamic_flag=flag,grid_value=cell))
    return result

class MapProbe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R4
        self.reservations={1:1};self.p=p=LoaderProbe(rom,reserve_sizes=self.reservations);self.observed=None;self.swap_values=[];self.active_bg1=False
        def hook(cpu,address,size,unused):
            if not self.active_bg1:raise ValueError('unexpected BG1 reader/swap during native layout load')
            if address==0x801F956:self.observed=cpu.reg_read(UC_ARM_REG_R4)
            else:self.swap_values.append(cpu.reg_read(p.regs[1]));cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        for address in (0x801F956,0x801F984):p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)

    def prepare(self,rom,scene,layers):
        p=self.p;p.cpu.mem_write(CONTEXT,bytes(0x2000));p.cursor=0x2100000;p.allocations.clear();p.allocation_requests.clear();p.transfers.clear();p.palettes.clear();self.reservations.clear()
        for layer in layers:
            for a in layer['attributes']:
                requested=a['width']*a['height']//2;capacity=len(a['data'])+int(a['implicit_last_zero'])
                self.reservations[requested]=max(self.reservations.get(requested,0),capacity)
        p.call(0x801E200,[CONTEXT,0x8000000+scene['layout_offset'],CONTEXT+0xB48,0])
        pointers={name:p.words(CONTEXT+field,3) for name,field in [('BG0',0xC5C),('BG1',0xBCC)]}
        return pointers,p.words(CONTEXT+0xC3C,2),[r for r in p.allocation_requests if r['capacity']>r['requested']]

    def bg0(self,pointer,width,height):
        p=self.p;p.cpu.mem_write(CONTEXT+0xC5C,struct.pack('<I',pointer));out=bytearray()
        for y in range(height):
            for x in range(width):out.append(native_call(p,0x801F5E4,[CONTEXT,x*8,y*8,0]))
        return bytes(out),0

    def bg1(self,pointer,width,height):
        p=self.p;p.cpu.mem_write(CONTEXT+0xBCC,struct.pack('<I',pointer));p.cpu.mem_write(CONTEXT+0xB90,struct.pack('<I',2));p.cpu.mem_write(CONTEXT+0xBC4,struct.pack('<I',0x2700000));out=bytearray();swaps=0
        self.active_bg1=True
        try:
            for y in range(height):
                for x in range(width):
                    self.observed=None;self.swap_values=[];p.cpu.mem_write(CONTEXT+0xE0C,b'\0')
                    native_call(p,0x801F8EC,[CONTEXT,((x-1)*8)&0xffffffff,(y+1)*8])
                    value=p.cpu.mem_read(CONTEXT+0xE0C,1)[0]
                    if self.observed!=value or self.swap_values!=([value] if value else []):raise ValueError('BG1 observation/swap capture mismatch')
                    out.append(value);swaps+=len(self.swap_values)
        finally:self.active_bg1=False
        return bytes(out),swaps

def synthetic_checks(probe):
    p=probe.p;width,height=12,10;raw=bytes((i*37+0xA5)&255 for i in range(width//2*height));pointer=0x2700000;grid=0x2740000
    p.cpu.mem_write(CONTEXT,bytes(0x2000));p.cpu.mem_write(pointer,raw);p.cpu.mem_write(CONTEXT+0xC3C,struct.pack('<II',width*8,height*8));p.cpu.mem_write(CONTEXT+0xC5C,struct.pack('<I',pointer));p.cpu.mem_write(CONTEXT+0xE10,struct.pack('<I',grid));p.cpu.mem_write(grid,bytes(64));cases=[]
    for spec in boundary_specs():
        p.cpu.mem_write(grid+4,bytes([spec['grid_value']]))
        actual=native_call(p,0x801F5E4,[CONTEXT,spec['x']&0xffffffff,spec['y']&0xffffffff,spec['dynamic_flag']]);wanted=bg0_value(raw,width,height,spec['x'],spec['y'],spec['dynamic_flag'],spec['grid_value'])
        if actual!=wanted:raise ValueError('native synthetic BG0 boundary mismatch')
        cases.append(dict(**spec,value=actual))
    wrappers=[]
    for x in (-1,0,1,3,4):
        for y in (0,1,3,4,5):
            actual=native_call(p,0x801F684,[CONTEXT,x&0xffffffff,y&0xffffffff]);wanted=bg0_value(raw,width,height,x*24,y*16)
            if actual!=wanted:raise ValueError('native coordinate-wrapper mismatch')
            wrappers.append(dict(x=x,y=y,value=actual))
    bg1=[]
    for w,h in [(12,8),(13,8)]:
        data=bytes((i*29+0x36)&255 for i in range(((w+1)//2)*h));p.cpu.mem_write(pointer,data);p.cpu.mem_write(CONTEXT+0xC3C,struct.pack('<II',w*8,h*8));actual,swaps=probe.bg1(pointer,w,h)
        if actual!=query_values(data,w,h,'BG1'):raise ValueError('native synthetic BG1 indexing mismatch')
        bg1.append(dict(width=w,height=h,raw_hex=data.hex(),native_values_hex=actual.hex(),swap_calls_suppressed=swaps))
    return dict(bg0_width=width,bg0_height=height,bg0_raw_hex=raw.hex(),bg0_cases=cases,coordinate_wrapper_cases=wrappers,bg1_fixtures=bg1)

def save_images(directory,image,storage,queries,width,height):
    image.save(directory/'layer.png')
    table=np.array(COLORS+[INVALID_COLOR]*240,dtype=np.uint8)
    colors=table[np.frombuffer(storage,dtype=np.uint8).reshape(height,width)].repeat(8,axis=0).repeat(8,axis=1)
    Image.fromarray(colors,'RGB').save(directory/'storage-values.png')
    values=np.frombuffer(queries,dtype=np.uint8).reshape(height,width);overlay=np.empty((height,width,4),dtype=np.uint8);overlay[:,:,:3]=table[values];overlay[:,:,3]=np.where(values==255,180,110)
    result=image.copy();result.alpha_composite(Image.fromarray(overlay.repeat(8,axis=0).repeat(8,axis=1),'RGBA'));result.save(directory/'native-query-overlay.png')

def build(root,rom,src):
    classified=read(root/'art/library/original-classification.json')
    if sha(rom)!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    probe=MapProbe(rom);synthetic=synthetic_checks(probe);scenes=[];planes=[];target=src/'map-attributes';target.mkdir(parents=True,exist_ok=True)
    for scene in resolve_scenes(rom):
        if scene['kind']!='base_scene':continue
        layers=parse_layout(rom,scene['layout_offset']);pointers,dimensions,reservations=probe.prepare(rom,scene,layers)
        scene_record=dict(scene_id=scene['scene_id'],layout_rom_offset=scene['layout_offset'],native_world_size=list(dimensions),reservation_overrides=reservations,no_attribute_layers=[]);scenes.append(scene_record)
        vram,known,_=load_banks(rom,scene['banks']);tag,palette,_=chunk(rom,scene['palette_offset'])
        if tag!=b'PAL ' or len(palette)!=512:raise ValueError('unexpected scene palette')
        slots=defaultdict(int)
        for ordinal,layer in enumerate(layers):
            slot=slots[layer['name']];slots[layer['name']]+=1
            if not layer['attributes']:
                scene_record['no_attribute_layers'].append(dict(layer=layer['name'],layer_ordinal=ordinal,layer_rom_offset=layer['rom_offset']));continue
            if layer['name'] not in ('BG0','BG1') or len(layer['attributes'])!=1:raise ValueError('unhandled attribute-bearing layer')
            a=layer['attributes'][0];width,height=a['width'],a['height']
            if (layer['width'],layer['height'])!=(width,height) or dimensions!=(width*8,height*8):raise ValueError('attribute/world geometry needs separate investigation')
            pointer=pointers[layer['name']][slot];raw=a['data']+(b'\0' if a['implicit_last_zero'] else b'')
            native_bytes=bytes(probe.p.cpu.mem_read(pointer,len(raw)))
            if native_bytes!=raw:raise ValueError('native attribute decode differs from source parser')
            queries,swaps=probe.bg0(pointer,width,height) if layer['name']=='BG0' else probe.bg1(pointer,width,height)
            if queries!=query_values(raw,width,height,layer['name']):raise ValueError('native attribute query matrix mismatch')
            storage=storage_values(raw,width,height);ident=f'scene.{scene["scene_id"]:03d}.{layer["name"]}.{slot}';relative='map-attributes/'+ident;directory=src/relative;directory.mkdir(parents=True,exist_ok=True)
            for name,blob in [('packed.bin',raw),('storage-values.bin',storage),('native-query-values.bin',queries),('tilemap.bin',layer['data'])]:(directory/name).write_bytes(blob)
            image,missing=render_layer(vram,known,palette,layer['data'],width,height)
            if missing:raise ValueError('attribute image references unknown tile data')
            save_images(directory,image,storage,queries,width,height)
            planes.append(dict(id=ident,scene_id=scene['scene_id'],layer=layer['name'],slot=slot,layer_ordinal=ordinal,
                layer_rom_offset=layer['rom_offset'],map_rom_offset=layer['map_offset'],attribute_rom_offset=a['rom_offset'],attribute_tag=a['tag'],
                width=width,height=height,implicit_last_zero=a['implicit_last_zero'],packed_hex=raw.hex(),packed_sha256=sha(raw),native_decoded_sha256=sha(native_bytes),
                storage_stride_nibbles=(width+1)&~1,native_reader_stride_nibbles=((width+1)&~1) if layer['name']=='BG0' else width,
                native_query_sha256=sha(queries),storage_histogram=histogram(storage),native_query_histogram=histogram(queries),
                reader_storage_mismatch_cells=sum(v!=255 and v!=storage[i] for i,v in enumerate(queries)),bg1_swap_calls_suppressed=swaps,
                tilemap_sha256=sha(layer['data']),directory=relative,layer_image=relative+'/layer.png',storage_image=relative+'/storage-values.png',query_image=relative+'/native-query-overlay.png'))
        if len(scenes)%10==0:print(f'MAP_ATTRIBUTES progress: {len(scenes)} base scenes, {len(planes)} planes',flush=True)
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],classification_sha256=digest(root/'art/library/original-classification.json'),selector_sha256=SELECTOR_HASH,
        contract=dict(base_scenes_only=True,native_layout_parser=0x801E200,bg0_reader=0x801F5E4,bg1_reader=0x801F8EC,coordinate_wrapper=0x801F684,
            native_layout_flag=0,high_nibble_first=True,bg0_query_grid_pixels=8,bg0_dynamic_flag=0,
            bg1_inverse_coordinate_fixture='x=(column-1)*8, y=(row+1)*8; layer-present condition supplied; swap effect isolated',
            guarded_allocation_reservations=True,rom_modified=False,variant_selection_injected=True,
            runtime_variant_activation_verified=False,role_dependent_walkability_verified=False,dynamic_occupancy_sources_verified=False,
            bg1_swap_effect_verified=False,occlusion_semantics_verified=False,demo_collision_changed=False,
            storage_view='row stride rounded up to even nibble count; kept distinct from actual reader indexing'),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in [(0x1F5E4,0x1F6CC),(0x1F8EC,0x1F984),(0x1FC08,0x1FC2C),(0x20004,0x20300)]],
        synthetic=synthetic,scenes=scenes,planes=planes,summary=summarize(scenes,planes,synthetic))

def summarize(scenes,planes,synthetic):
    return dict(base_scenes=len(scenes),attribute_planes=len(planes),layer_counts=dict(sorted(Counter(p['layer'] for p in planes).items())),
        cells=sum(p['width']*p['height'] for p in planes),native_bg0_queries=sum(p['width']*p['height'] for p in planes if p['layer']=='BG0'),native_bg1_fixture_queries=sum(p['width']*p['height'] for p in planes if p['layer']=='BG1'),
        no_attribute_layers=sum(len(s['no_attribute_layers']) for s in scenes),reserved_allocation_scenes=sum(bool(s['reservation_overrides']) for s in scenes),
        reservation_events=sum(len(s['reservation_overrides']) for s in scenes),bg1_swap_calls_suppressed=sum(p['bg1_swap_calls_suppressed'] for p in planes),
        reader_storage_mismatch_cells=sum(p['reader_storage_mismatch_cells'] for p in planes),synthetic_boundary_cases=len(synthetic['bg0_cases']),coordinate_wrapper_cases=len(synthetic['coordinate_wrapper_cases']),synthetic_bg1_queries=sum(s['width']*s['height'] for s in synthetic['bg1_fixtures']))

def validate(root,data):
    classified=read(root/'art/library/original-classification.json');c=data['contract']
    if data['schema_version']!=1 or data['rom_sha256']!=classified['rom_sha256'] or data['classification_sha256']!=digest(root/'art/library/original-classification.json') or data['selector_sha256']!=SELECTOR_HASH:raise ValueError('stale map attribute source')
    for key in ('rom_modified','runtime_variant_activation_verified','role_dependent_walkability_verified','dynamic_occupancy_sources_verified','bg1_swap_effect_verified','occlusion_semantics_verified','demo_collision_changed'):
        if c[key]:raise ValueError('unsupported map attribute scope')
    if not c['guarded_allocation_reservations'] or not c['variant_selection_injected'] or c['bg0_reader']!=0x801F5E4 or c['bg1_reader']!=0x801F8EC:raise ValueError('unsupported map reader contract')
    synthetic=data['synthetic'];raw=bytes.fromhex(synthetic['bg0_raw_hex'])
    if (synthetic['bg0_width'],synthetic['bg0_height'])!=(12,10) or len(synthetic['bg0_cases'])!=len(boundary_specs()):raise ValueError('synthetic boundary coverage mismatch')
    for e,spec in zip(synthetic['bg0_cases'],boundary_specs()):
        if any(e[k]!=v for k,v in spec.items()) or e['value']!=bg0_value(raw,12,10,e['x'],e['y'],e['dynamic_flag'],e['grid_value']):raise ValueError('synthetic boundary result mismatch')
    if [(e['x'],e['y']) for e in synthetic['coordinate_wrapper_cases']]!=[(x,y) for x in (-1,0,1,3,4) for y in (0,1,3,4,5)]:raise ValueError('wrapper coverage mismatch')
    for e in synthetic['coordinate_wrapper_cases']:
        if e['value']!=bg0_value(raw,12,10,e['x']*24,e['y']*16):raise ValueError('wrapper result mismatch')
    if [(e['width'],e['height']) for e in synthetic['bg1_fixtures']]!=[(12,8),(13,8)]:raise ValueError('synthetic BG1 coverage mismatch')
    for e in synthetic['bg1_fixtures']:
        out=query_values(bytes.fromhex(e['raw_hex']),e['width'],e['height'],'BG1')
        if e['native_values_hex']!=out.hex() or e['swap_calls_suppressed']!=sum(v!=0 for v in out):raise ValueError('synthetic BG1 result mismatch')
    scenes={s['scene_id']:s for s in data['scenes']};ids=set();plane_scenes=set()
    expected_scenes={int(e['id'].rsplit('.',1)[1]) for e in classified['entries'] if e['kind']=='scene' and e['category']=='scene_background'}
    known_attributes={e['rom_offset'] for e in classified['entries'] if e['category']=='map_attributes'}
    if len(scenes)!=91 or set(scenes)!=expected_scenes:raise ValueError('base attribute scene coverage mismatch')
    for s in scenes.values():
        for r in s['reservation_overrides']:
            if not 0<r['requested']<r['capacity']:raise ValueError('invalid guarded allocation record')
    for p in data['planes']:
        if p['id'] in ids or p['scene_id'] not in scenes:raise ValueError('duplicate/unknown attribute plane')
        ids.add(p['id']);plane_scenes.add(p['scene_id']);raw=bytes.fromhex(p['packed_hex']);w,h=p['width'],p['height'];storage=storage_values(raw,w,h);queries=query_values(raw,w,h,p['layer'])
        if p['attribute_rom_offset'] not in known_attributes:raise ValueError('unknown original attribute resource')
        if len(raw)!=((w+1)//2)*h or scenes[p['scene_id']]['native_world_size']!=[w*8,h*8]:raise ValueError('attribute geometry mismatch')
        if p['packed_sha256']!=sha(raw) or p['native_decoded_sha256']!=sha(raw) or p['native_query_sha256']!=sha(queries):raise ValueError('attribute decode/query mismatch')
        if p['storage_stride_nibbles']!=(w+1)&~1 or p['native_reader_stride_nibbles']!=(((w+1)&~1) if p['layer']=='BG0' else w):raise ValueError('attribute stride mismatch')
        if p['storage_histogram']!=histogram(storage) or p['native_query_histogram']!=histogram(queries) or p['reader_storage_mismatch_cells']!=sum(v!=255 and v!=storage[i] for i,v in enumerate(queries)):raise ValueError('attribute counts mismatch')
        if p['bg1_swap_calls_suppressed']!=(sum(v!=0 for v in queries) if p['layer']=='BG1' else 0):raise ValueError('attribute swap capture mismatch')
    if plane_scenes!=set(scenes) or data['summary']!=summarize(data['scenes'],data['planes'],synthetic):raise ValueError('stale map attribute coverage/summary')

def report(data):
    s=data['summary'];return f'''# 原地图属性平面与读取边界

覆盖 {s['base_scenes']} 个基础场景、{s['attribute_planes']} 个属性平面（BG0 {s['layer_counts']['BG0']}、BG1 {s['layer_counts']['BG1']}），共 {s['cells']} 个图形格。另有 {s['no_attribute_layers']} 个无属性层，保持未附加属性，不捏造通行值。

## 原读取证据

- 所有平面均用原布局解析 0x0801E200（flag=0）装载；原解码字节与独立解析逐字节一致。各变体分别指向其实际属性缓冲区，不指定剧情默认变体。
- BG0 原 0x0801F5E4 共执行 {s['native_bg0_queries']} 个图形格原点查询，动态标志为 0。x<0、x>像素宽度-24、y<=15、y>像素高度-16 返回 0xFF；其他位置按 8 像素取图形格，行跨度向上取偶数半字节，偶数索引取高位、奇数取低位。
- BG1 原 0x0801F8EC 共执行 {s['native_bg1_fixture_queries']} 次反向坐标夹具：x=(列-1)*8，y=(行+1)*8，提供层存在条件并捕获 0x0801F984 的层交换请求，不执行交换。已逐次观测原读值，包含值为零且不发请求的路径。这不是实际角色位置模拟。
- BG1 在该夹具下按未取偶的行宽连续索引；存储着色图保留取偶行跨度，两者分开保存。原返回矩阵与存储视图不同的有效格共 {s['reader_storage_mismatch_cells']} 个，不把这种差异自动修正或解释为阻挡。
- 合成用例包含 {s['synthetic_boundary_cases']} 个边界/动态标志检查、{s['coordinate_wrapper_cases']} 个 24×16 坐标换算检查、{s['synthetic_bg1_queries']} 个 BG1 读值夹具点。动态网格单元为 0xFF 时能屏蔽 BG0 查询；动态占用的来源与实战状态尚未核对。

## 奇数宽度的隔离缓冲区

{s['reserved_allocation_scenes']} 个场景出现 {s['reservation_events']} 次原申请长度小于解码数据长度。只在隔离探针中扩大缓冲区容量，保存原申请长度与测试容量，继续检查尾部保护；不修改 ROM，也不声称原运行堆布局已复现。

## 查看与范围

完整包 map-attributes/index.html 提供每个原图层、属性值着色图、原返回值叠图和点选格值。颜色只表示数值类别，0xFF 灰色表示该查询的边界返回，均不直接等于最终通行结果。所有 PNG 按原图层及变体重新生成，避免把场景 001 的不同属性平面叠到同一覆盖图片上。

角色类型、方向、多点采样、动态占用、地图事件和 BG1 层交换效果仍待分别验证；Demo 通行数据未更改。机器数据见 [map-attributes.json](map-attributes.json)。
'''

def preview(src,data):
    target=src/'map-attributes';payload=json.dumps(dict(planes=data['planes']),ensure_ascii=False).replace('<','\\u003c')
    legend=' '.join(f'<span style="background:rgb{color};padding:5px">{i:X}</span>' for i,color in enumerate(COLORS))+' <span style="background:#414141;color:white;padding:5px">FF</span>'
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>原地图属性平面</title><style>body{font:16px sans-serif;background:#eee;padding:24px}img{image-rendering:pixelated;max-width:100%;cursor:crosshair}button,input,select{padding:8px;margin:4px}pre{white-space:pre-wrap;overflow-wrap:anywhere}.legend{line-height:3}</style><h1>原地图属性平面</h1><p><a href="../index.html">返回素材库</a> · <a href="../MAP-ATTRIBUTES.md">证据与边界</a></p><p>颜色是数值类别，不是最终通行判定。BG1 使用反向坐标夹具并隔离层交换，不代表实际角色位置。变体条件、角色通行和动态占用待查；Demo 未修改。</p><div class="legend">'''+legend+'''</div><label>场景或图层 <input id="query" type="search"></label><select id="plane"></select><p id="count"></p><div><button data-view="layer_image">原图层</button><button data-view="storage_image">存储值着色</button><button data-view="query_image">原返回值叠图</button></div><p id="info"></p><p id="cell">点选图片查看图形格数值</p><img id="picture" alt="原地图属性核对"><details><summary>原数据与查询范围</summary><pre id="metadata"></pre></details><script type="application/json" id="data">'''+payload+'''</script><script>
const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id);let filtered=[],active=null,view='query_image';
function nibble(hex,index){const b=parseInt(hex.slice(Math.floor(index/2)*2,Math.floor(index/2)*2+2),16);return index%2?b&15:b>>4}
function values(p,x,y){const storage=nibble(p.packed_hex,y*p.storage_stride_nibbles+x);let query;if(p.layer==='BG0'&&(x*8>p.width*8-24||y*8<=15||y*8>p.height*8-16))query=255;else query=nibble(p.packed_hex,y*p.native_reader_stride_nibbles+x);return {storage,query}}
function show(){active=filtered[$('plane').selectedIndex];$('picture').hidden=!active;$('metadata').textContent=active?JSON.stringify(active,null,2):'';if(!active){$('info').textContent='';return}$('picture').src='../'+active[view];$('info').textContent=`${active.id} · ${active.width}×${active.height} 个 8 像素图形格 · ${active.layer==='BG0'?'静态原查询':'BG1 反向坐标夹具'}`;$('cell').textContent='点选图片查看图形格数值'}
function filter(){const q=$('query').value.trim().toUpperCase();filtered=data.planes.filter(p=>!q||p.id.toUpperCase().includes(q)||String(p.scene_id)===q);$('plane').replaceChildren();for(const p of filtered){const option=document.createElement('option');option.textContent=p.id;$('plane').append(option)}$('count').textContent=`${filtered.length} / ${data.planes.length} 个属性平面`;show()}
$('query').addEventListener('input',filter);$('plane').onchange=show;for(const button of document.querySelectorAll('button[data-view]'))button.onclick=()=>{view=button.dataset.view;show()};$('picture').onclick=event=>{if(!active)return;const rect=$('picture').getBoundingClientRect(),x=Math.floor((event.clientX-rect.left)/rect.width*active.width),y=Math.floor((event.clientY-rect.top)/rect.height*active.height);if(x<0||x>=active.width||y<0||y>=active.height)return;const v=values(active,x,y);$('cell').textContent=`图形格 (${x}, ${y}) · 存储 0x${v.storage.toString(16).toUpperCase()} · 原查询 0x${v.query.toString(16).toUpperCase()}（非最终通行判定）`};filter();
</script></html>'''
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/map-attributes.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('MAP-ATTRIBUTES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale map attribute report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('MAP-ATTRIBUTES.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('MAP_ATTRIBUTES: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
