#!/usr/bin/env python3
"""Build explicitly labelled map-state previews from event-script patch recipes."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from PIL import Image,ImageDraw

try:
    from .classify_original_assets import read,digest
    from .assemble_rotdd import parse_layout,load_banks,render_layer
    from .extract_rotdd import chunk
    from .investigate_original_gaps import LoaderProbe,patch_rectangle,ResourceError
except ImportError:
    from classify_original_assets import read,digest
    from assemble_rotdd import parse_layout,load_banks,render_layer
    from extract_rotdd import chunk
    from investigate_original_gaps import LoaderProbe,patch_rectangle,ResourceError


def sha(data):return hashlib.sha256(data).hexdigest()


def patch_contract():
    return {'coordinate_unit':'8px background tile','source_slot_range':[0,2],'destination_primary_slot':0,
            'require_within_bounds':True,'attribute_x_alignment_tiles':2,'patch_width_alignment_tiles':2,
            'map_bytes_per_tile':2,'attribute_row_stride_bytes':'ceil(width_tiles / 2)',
            'automatic_activation':False,'mode':'one_patch_from_fresh_base',
            'collision_grid':'not_inferred_from_attribute_bytes'}


def unpack_attributes(attribute):
    data=attribute['data']
    return data+b'\0' if attribute.get('implicit_last_zero') else data


def recipes(events):
    grouped={}
    for placement in events['placements']:
        for context in placement['contexts']:
            if not context['single_auxiliary_recipe']:continue
            if not all(l['within_base_bounds'] and l['attribute_alignment_verified'] for l in context['selected_layers']):continue
            base,auxiliary=context['base_selector_id'],context['auxiliary_selector_ids'][0]
            slot=placement['slot'];x,y=placement['tile_xy']
            key=f'rom.map-state.{base:03d}.aux{auxiliary:03d}.s{slot}.x{x}.y{y}'
            item=grouped.setdefault(key,{'id':key,'base_selector_id':base,'auxiliary_selector_id':auxiliary,
                        'source_slot':slot,'destination_tile_xy':[x,y],'script_uses':[]})
            use={'placement_id':placement['id'],'line':placement['line'],'label':placement['label'],
                 'rom_offset':placement['rom_offset'],'lexical_guards':placement['lexical_guards'],
                 'evidence':context['evidence'],'base_load_line':context['base_load']['line'],
                 'auxiliary_load_lines':[a['line'] for a in context['auxiliary_loads']]}
            if use not in item['script_uses']:item['script_uses'].append(use)
    return [grouped[key] for key in sorted(grouped)]


def render_composite(layers,vram,known,palette,output):
    rendered={};records=[]
    for layer in layers:
        image,missing=render_layer(vram,known,palette,layer['data'],layer['width'],layer['height'])
        if missing:raise ResourceError('patch refers to tiles outside captured base banks')
        if output is not None:image.save(output/(layer['name']+'.png'))
        rendered[layer['name']]=image
        map_name=layer['name']+'-map.bin'
        if output is not None:(output/map_name).write_bytes(layer['data'])
        metadata={'name':layer['name'],'width':layer['width'],'height':layer['height'],
                  'map_file':map_name,'map_sha256':sha(layer['data']),'attributes':[]}
        for n,attribute in enumerate(layer['attributes']):
            data=unpack_attributes(attribute);name=f"{layer['name']}-attributes-{n}.bin"
            if output is not None:(output/name).write_bytes(data)
            metadata['attributes'].append({'file':name,'sha256':sha(data),'width':attribute['width'],'height':attribute['height'],
                                           'implicit_tail_materialized':bool(attribute.get('implicit_last_zero'))})
        records.append(metadata)
    first=int.from_bytes(palette[:2],'little')
    composite=Image.new('RGBA',rendered['BG0'].size,((first&31)*255//31,((first>>5)&31)*255//31,((first>>10)&31)*255//31,255))
    composite.alpha_composite(rendered['BG0'])
    if 'BG1' in rendered:composite.alpha_composite(rendered['BG1'])
    return composite,records


def build(root,src,rom):
    events=read(root/'art/library/scene-events.json')
    if sha(rom)!=events['rom_sha256']:raise ValueError('wrong ROM')
    scenes={s['scene_id']:s for s in read(src/'scenes/manifest.json')['scenes']}
    items=recipes(events);target=src/'scene-states';target.mkdir(parents=True,exist_ok=True)
    previews=[]
    for item in items:
        base=scenes[item['base_selector_id']];aux=scenes[item['auxiliary_selector_id']]
        all_base=parse_layout(rom,base['layout_offset'])
        first={}
        for layer in all_base:first.setdefault(layer['name'],layer)
        # Native patch application targets slot zero of each primary layer.
        layers=[first[name] for name in ('BG0','BG1') if name in first]
        vram,known,_=load_banks(rom,base['banks']);_,palette,_=chunk(rom,base['palette_offset'])
        before,_=render_composite(layers,vram,known,palette,None)
        auxiliary=[]
        for update in aux['updates']:auxiliary+=parse_layout(rom,update['layout_offset'])
        selected={}
        for name in ('BG0','BG1'):
            candidates=[l for l in auxiliary if l['name']==name]
            if candidates:selected[name]=candidates[item['source_slot']]
        reserve_sizes={}
        for layer in layers:
            if layer['width']%2:
                requested=layer['width']*layer['height']//2
                reserve_sizes[requested]=((layer['width']+1)//2)*layer['height']
        # The isolated allocator reserves the full known row-padded attribute stream.
        # This does not establish the original heap allocator's usable block size.
        probe=LoaderProbe(rom,reserve_sizes=reserve_sizes)
        probe.call(0x801E200,[0x2000000,0x8000000+base['layout_offset'],0x2000B48,0])
        for update in aux['updates']:probe.call(0x801E3F0,[0x2000000,0x8000000+update['layout_offset'],0,0])
        x,y=item['destination_tile_xy']
        probe.call(0x801E418,[0x2000000,item['source_slot'],x,y])
        patch_sizes=[]
        for layer in layers:
            patch=selected.get(layer['name'])
            if patch is not None:
                layer['data']=patch_rectangle(layer['data'],layer['width'],layer['height'],patch['data'],patch['width'],patch['height'],x,y)
                patch_sizes.append([patch['width'],patch['height']])
                if len(layer['attributes'])!=1 or len(patch['attributes'])!=1:raise ResourceError('attribute pairing needs review')
                attribute=layer['attributes'][0];replacement=patch['attributes'][0]
                attribute['data']=patch_rectangle(unpack_attributes(attribute),(layer['width']+1)//2,layer['height'],
                    unpack_attributes(replacement),patch['width']//2,patch['height'],x//2,y,1)
                attribute['implicit_last_zero']=False
            map_field,attribute_field=(0x100,0x114) if layer['name']=='BG0' else (0x70,0x84)
            pointer=probe.words(0x2000B48+map_field,1)[0]
            if bytes(probe.cpu.mem_read(pointer,len(layer['data'])))!=layer['data']:raise ResourceError('real base native map patch mismatch')
            pointer=probe.words(0x2000B48+attribute_field,1)[0]
            expected=unpack_attributes(layer['attributes'][0])
            if bytes(probe.cpu.mem_read(pointer,len(expected)))!=expected:raise ResourceError('real base native attribute patch mismatch')
        directory=f"scene-states/base{base['scene_id']:03d}-aux{aux['scene_id']:03d}-s{item['source_slot']}-x{x}-y{y}"
        output=src/directory;output.mkdir(parents=True,exist_ok=True)
        image,metadata=render_composite(layers,vram,known,palette,output)
        before.save(output/'before.png')
        image.save(output/'composite.png')
        review=image.copy();draw=ImageDraw.Draw(review)
        width,height=patch_sizes[0]
        draw.rectangle((x*8,y*8,(x+width)*8-1,(y+height)*8-1),outline=(255,0,255,255),width=2)
        review.save(output/'patch-location.png')
        (output/'palette.bin').write_bytes(palette)
        item.update(image=directory+'/composite.png',location_image=directory+'/patch-location.png',
                    before_image=directory+'/before.png',
                    width=image.width,height=image.height,tile_px=8,directory=directory,layers=metadata,
                    native_full_destination_byte_exact=True,default_state=False,activation='requires_script_state_review',
                    collision_semantics='not_decoded',base_render_slots={'BG0':0,'BG1':0},
                    composition='BG0+BG1 only; alternate BG10 and runtime blending not selected',
                    allocator_capacity_adjustments=[a for a in probe.allocation_requests if a['requested']!=a['capacity']],
                    banks=base['banks'],palette_offset=base['palette_offset'])
        (output/'metadata.json').write_text(json.dumps(item,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        previews.append(item)
    data={'schema_version':1,'rom_sha256':events['rom_sha256'],'scene_events_sha256':digest(root/'art/library/scene-events.json'),
          'summary':{'map_state_recipes':len(items),'native_real_map_patch_cases':len(items),'default_states_assigned':0},'states':items,
          'contract':patch_contract(),
          'limitations':['Each preview applies one patch to a fresh base; earlier patches or event order may change the actual state.',
                         'Script guards, callbacks and gameplay reachability remain unverified; no preview is a default state.',
                         'These previews do not include actors, camera, palette effects, BG10 selection or complete collision semantics.']}
    return data


def validate(root,data):
    events=read(root/'art/library/scene-events.json')
    if data['rom_sha256']!=events['rom_sha256'] or data['scene_events_sha256']!=digest(root/'art/library/scene-events.json'):raise ValueError('stale scene states')
    expected={r['id']:r for r in recipes(events)}
    if len(data['states'])!=len(expected) or {s['id'] for s in data['states']}!=set(expected):raise ValueError('recipe coverage differs')
    for state in data['states']:
        for key in ('base_selector_id','auxiliary_selector_id','source_slot','destination_tile_xy','script_uses'):
            if state[key]!=expected[state['id']][key]:raise ValueError('state recipe does not match script evidence')
        if state['default_state'] or state['activation']!='requires_script_state_review':raise ValueError('unverified map activation')
        if not state['native_full_destination_byte_exact']:raise ValueError('real map native patch not verified')
        if state['width']%8 or state['height']%8 or state['tile_px']!=8:raise ValueError('invalid tile coordinate scale')
    if data['contract']!=patch_contract():raise ValueError('unverified patch contract')


def report(data):
    return '\n'.join(['# 脚本地图状态预览与接入约定','',
        f"生成 {len(data['states'])} 种主地图、增量入口、槽号与坐标的独立组合；全部在真实主地图布局上执行原 0x0801E418，并逐字节核对整个布局和属性缓冲区。",'',
        '每张预览都是“新加载主地图 + 一个补丁”。它不是累计事件进程，不能取代早先补丁或原事件执行顺序。主地图使用 BG0/BG1 的第 0 缓冲槽；未自动选择 BG10、调色或混合状态。',
        '没有设置默认状态，没有把属性字节解释成可行走边界。脚本条件和回调触发时状态需要继续验证。','',
        '99 图块宽的基础地图，其属性每行占 50 字节。原加载路径请求分配的长度与按行补齐的解码长度不同；隔离分配器明确预留完整已知输出容量，调整值逐项记录。此处不判断原堆分配器的实际块容量。Windows 必须按行计算属性大小，不能直接用宽×高÷2。','',
        '## Windows 接入','',
        '- 坐标单位为 8 像素背景图块；人物移动格的尺寸需独立确认。',
        '- 源槽号限定 0～2；原复制函数写入主地图第 0 槽。',
        '- 应用前检查目标矩形完全位于主地图内；本轮属性复制只验证偶数 X 与偶数补丁宽度。',
        '- 布局和属性一起更新；属性通行含义尚未还原，不直接转为碰撞层。',
        '- 用稳定 ID 绑定事件状态，保留条件、来源脚本行和所需基础图块库。未验证条件的组合只供查看。','',
        '机器数据：[scene-states.json](scene-states.json)。整理包 `scene-states/` 保存图像、补丁位置框、二进制布局、属性、色板和元数据。',''])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--src',type=Path);parser.add_argument('--rom',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=args.root.resolve();path=root/'art/library/scene-states.json'
    if args.check:
        data=read(path);validate(root,data)
        if (path.parent/'SCENE-STATES.md').read_text(encoding='utf-8')!=report(data):raise ValueError('stale scene state report')
    else:
        if args.src is None or args.rom is None:parser.error('--src and --rom required')
        data=build(root,args.src,args.rom.read_bytes());validate(root,data)
        text=json.dumps(data,ensure_ascii=False,indent=2)+'\n';path.write_text(text,encoding='utf-8');(args.src/'scene-states/manifest.json').write_text(text,encoding='utf-8');(path.parent/'SCENE-STATES.md').write_text(report(data),encoding='utf-8')
    print('SCENE_STATES: PASSED '+json.dumps(data['summary'],sort_keys=True))
    return 0


if __name__=='__main__':raise SystemExit(main())
