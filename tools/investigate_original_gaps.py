#!/usr/bin/env python3
"""Resolve non-sprite CHAR chains and inspect incremental scene loader behavior."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from PIL import Image, ImageDraw

try:
    from .extract_rotdd import chunk, ResourceError
    from .assemble_rotdd import parse_layout, load_banks, render_layer
    from .classify_original_assets import read, digest
except ImportError:
    from extract_rotdd import chunk, ResourceError
    from assemble_rotdd import parse_layout, load_banks, render_layer
    from classify_original_assets import read, digest


LOADER_HASHES = [(0x1E200,0x20300,"46774f45618d23db125f0d799088e71bbe8aaa3bf4a7c407df347d88ec2d2a91"),
                 (0x1E418,0x1E550,"74fc52e7f0ab3516bf3e8c16565189a11fccc7f7f878e7355a4ebafd85778dc9"),
                 (0x20510,0x208B4,"af626b1b370ae251fa26c10fbed48bd226fb867e4bbff8be2ccb784e9c7bcd2e")]
FOUR_BIT_ROOTS = {0x321DF4:0x30C4,0x6C7FD0:0x30A4}
EIGHT_BIT_LITERALS = {0x32A2E0:0x30C8,0x69C9E8:0x3028,0x6B6F34:0x3068,0x6BC668:0x3078,
                      0x6C26D0:0x3088,0x6CF900:0x30A8,0x6D36FC:0x30E0,0x6D5050:0x30F8}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def standalone_chain(rom, offset):
    tag, tiles, end = chunk(rom,offset)
    if tag != b"CHAR" or not tiles or len(tiles)%32:
        raise ResourceError("standalone background must start with raw CHAR")
    tag, palette, layout = chunk(rom,end)
    if tag != b"PAL " or len(palette)!=512:
        raise ResourceError("standalone background must have direct 512-byte PAL")
    layers = parse_layout(rom,layout)
    if len(layers)!=1 or layers[0]["name"]!="BG0":
        raise ResourceError("unsupported standalone layout")
    return tiles,palette,layers[0],end,layout


def render_standalone(tiles,palette,layer,bpp):
    """Reproduce uploaded tile data and the explicit zero tail tile(s)."""
    import numpy as np
    if bpp not in (4,8) or len(tiles)>0x7FC0:
        raise ResourceError("invalid standalone tile upload")
    vram = bytearray(0x8000)
    vram[:len(tiles)] = tiles
    unit = 64 if bpp==8 else 32
    known = set(range(len(tiles)//unit)) | set(range(0x7FC0//unit,0x8000//unit))
    entries = struct.unpack('<'+'H'*(layer['width']*layer['height']),layer['data'])
    if any((e&1023) not in known for e in entries):
        raise ResourceError("standalone references non-uploaded tile")
    raw = np.frombuffer(vram,dtype=np.uint8)
    pixels = raw.reshape(-1,8,8) if bpp==8 else np.stack([raw&15,raw>>4],axis=-1).reshape(-1,8,8)
    colors=[]
    for value in struct.unpack('<256H',palette):
        colors.append(((value&31)*255//31,((value>>5)&31)*255//31,((value>>10)&31)*255//31,255))
    colors=np.array(colors,dtype=np.uint8)
    result=np.zeros((layer['height']*8,layer['width']*8,4),dtype=np.uint8)
    for index,entry in enumerate(entries):
        tile=pixels[entry&1023]
        if entry&1024: tile=tile[:,::-1]
        if entry&2048: tile=tile[::-1]
        rgba=colors[tile+(0 if bpp==8 else (entry>>12)*16)].copy()
        rgba[tile==0,3]=0
        x,y=index%layer['width'],index//layer['width']
        result[y*8:y*8+8,x*8:x*8+8]=rgba
    return Image.fromarray(result)


def palette_usage(tiles,layer,bpp,full_upload=False):
    used=set();unit=64 if bpp==8 else 32
    for entry in struct.unpack('<'+'H'*(layer['width']*layer['height']),layer['data']):
        start=(entry&1023)*unit
        raw=tiles[start:start+unit] if start<len(tiles) else bytes(unit)
        indices=set(raw) if bpp==8 else {value for byte in raw for value in (byte&15,byte>>4)}
        # Color zero is transparent on a text background, regardless of bank.
        used.update(i+(0 if bpp==8 else (entry>>12)*16) for i in indices if i)
    uploaded=set(range(256)) if full_upload else (set(range(160)) if bpp==8 else set(range(160,176)))
    return sorted(used-uploaded)


class LoaderProbe:
    """Isolated native loaders: real parsing/decode; allocation and queued DMA stubbed."""
    def __init__(self,rom,reserve_sizes=None):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
        self.regs=[UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
        self.sp,self.lr,self.pc=UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
        self.cpu=cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
        for address,size in [(0x8000000,0x2000000),(0x2000000,0x800000),(0x3000000,0x8000),(0x4000000,0x1000)]:
            cpu.mem_map(address,size)
        cpu.mem_write(0x8000000,rom)
        self.cursor=0x2100000
        self.allocations=[]
        self.allocation_requests=[]
        reserve_sizes=reserve_sizes or {}
        self.transfers=[]
        self.palettes=[]
        def hook(cpu,address,size,unused):
            r=[cpu.reg_read(reg) for reg in self.regs]
            if address in (0x8000450,0x800A5B4):
                requested=r[1] if address==0x800A5B4 else r[0]
                length=max(requested,reserve_sizes.get(requested,0)) if address==0x8000450 else requested
                if not 0<length<=0x400000: raise ResourceError('unexpected native allocation')
                pointer=self.cursor; self.cursor+=(length+31)//32*32+32
                if self.cursor>=0x2700000: raise ResourceError('native arena full')
                cpu.mem_write(pointer,bytes(length)+b'\xA5'*32)
                self.allocations.append((pointer,length))
                self.allocation_requests.append({'requested':requested,'capacity':length})
                cpu.reg_write(self.regs[0],pointer)
            elif address==0x8020C44:
                self.transfers.append({'size':r[1],'source':r[2],'destination':r[3]})
            elif address==0x80206E4:
                self.palettes.append({'size':r[1],'destination_offset':r[2],'source':r[3]})
            cpu.reg_write(self.pc,cpu.reg_read(self.lr))
        # Release of old buffers is isolated; no original allocator/global manager runs.
        for address in (0x8000450,0x800A5B4,0x800A688,0x80206F8,0x8020C44,0x80206E4):
            cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)

    def call(self,address,args):
        cpu=self.cpu
        for reg,value in zip(self.regs,args):cpu.reg_write(reg,value)
        cpu.reg_write(self.sp,0x3007000);cpu.reg_write(self.lr,0x3000001)
        cpu.emu_start(address|1,0x3000000,timeout=10_000_000,count=8_000_000)
        if cpu.reg_read(self.pc)!=0x3000000:raise ResourceError('native loader did not return')
        for pointer,length in self.allocations:
            if bytes(cpu.mem_read(pointer+length,32))!=b'\xA5'*32:raise ResourceError(f'native loader overflow at {pointer:08X}, length {length}, guard {bytes(cpu.mem_read(pointer+length,32)).hex()}')

    def words(self,address,count):
        return struct.unpack('<'+'I'*count,self.cpu.mem_read(address,4*count))


def layer_record(layer,output,relative):
    result={key:value for key,value in layer.items() if key not in ('data','attributes')}
    output.mkdir(parents=True,exist_ok=True)
    name=f'{relative}/map.bin'
    (output/'map.bin').write_bytes(layer['data'])
    result.update(map_file=name,map_sha256=sha(layer['data']),attributes=[])
    for index,attribute in enumerate(layer['attributes']):
        data=attribute['data']
        (output/f'attributes-{index}.bin').write_bytes(data)
        result['attributes'].append({**{k:v for k,v in attribute.items() if k!='data'},'sha256':sha(data),'file':f'{relative}/attributes-{index}.bin'})
    return result


def patch_rectangle(destination,width,height,source,patch_width,patch_height,x,y,unit=2):
    """Bounded rectangle model in tile or packed-attribute cells; no clipping."""
    if any(type(value) is not int for value in (width,height,patch_width,patch_height,x,y,unit)):
        raise ValueError('integer rectangle required')
    if min(width,height,patch_width,patch_height,unit)<=0 or min(x,y)<0 or x+patch_width>width or y+patch_height>height:
        raise ValueError('rectangle outside destination')
    if len(destination)!=width*height*unit or len(source)!=patch_width*patch_height*unit:
        raise ValueError('rectangle buffer size mismatch')
    result=bytearray(destination)
    for row in range(patch_height):
        start=((y+row)*width+x)*unit
        result[start:start+patch_width*unit]=source[row*patch_width*unit:(row+1)*patch_width*unit]
    return bytes(result)


def verify_patch_consumer(rom,scene,layers):
    """Place each auxiliary slot in a synthetic base, compare every destination byte."""
    def tagged(tag,payload):return tag+struct.pack('<I',len(payload))+payload
    width,height,x,y=96,96,2,4
    original_map=struct.pack('<H',0x1234)*(width*height)
    original_attributes=bytes([0xAB])*(width//2*height)
    def literal_stream(data):return b''.join(b'\xFF'+data[pos:pos+8] for pos in range(0,len(data),8))
    encoded_map,encoded_attributes=literal_stream(original_map),literal_stream(original_attributes)
    layout=b''.join(tagged(name,tagged(b'MAPS',struct.pack('<III',width,height,len(encoded_map))+encoded_map)+
                           tagged(b'ATTS',struct.pack('<III',width,height,len(encoded_attributes))+encoded_attributes)) for name in (b'BG0 ',b'BG1 '))+b'END '
    count=max(Counter(l['name'] for l in layers).values())
    results=[]
    for slot in range(count):
        probe=LoaderProbe(rom)
        probe.cpu.mem_write(0x9F00000,layout)
        probe.call(0x801E200,[0x2000000,0x9F00000,0x2000B48,0])
        for update in scene['updates']:probe.call(0x801E3F0,[0x2000000,0x8000000+update['layout_offset'],0,0])
        before={name:bytes(probe.cpu.mem_read(probe.words(0x2000B48+field,1)[0],len(original_map))) for name,field in [('BG0',0x100),('BG1',0x70)]}
        if any(value!=original_map for value in before.values()):raise ResourceError('synthetic base did not initialize correctly')
        probe.call(0x801E418,[0x2000000,slot,x,y])
        for name,map_field,attribute_field in [('BG0',0x100,0x114),('BG1',0x70,0x84)]:
            candidates=[l for l in layers if l['name']==name]
            chosen=candidates[slot] if slot<len(candidates) else None
            if candidates and chosen is None:raise ResourceError('asymmetric auxiliary variant slots need separate fixture')
            expected=original_map if chosen is None else patch_rectangle(original_map,width,height,chosen['data'],chosen['width'],chosen['height'],x,y)
            pointer=probe.words(0x2000B48+map_field,1)[0]
            if bytes(probe.cpu.mem_read(pointer,len(expected)))!=expected:raise ResourceError(f"native patch consumer map differs scene {scene['scene_id']} slot {slot} {name}; baseline {before[name][:24].hex()} actual {bytes(probe.cpu.mem_read(pointer,24)).hex()}")
            attributes=original_attributes
            if chosen is not None and chosen['attributes']:
                attribute=chosen['attributes'][0];encoded=attribute['data']
                if attribute.get('implicit_last_zero'):encoded+=b'\0'
                attributes=patch_rectangle(attributes,width//2,height,encoded,chosen['width']//2,chosen['height'],x//2,y,1)
            pointer=probe.words(0x2000B48+attribute_field,1)[0]
            if bytes(probe.cpu.mem_read(pointer,len(attributes)))!=attributes:raise ResourceError('native patch consumer attributes differ')
        results.append({'slot':slot,'tile_xy':[x,y],'base_tiles':[width,height],
                        'map_and_attribute_destination_byte_exact':True})
    return results


def investigate(root,src,rom):
    index=read(root/'art/library/original-index.json')
    if sha(rom)!=index['rom_sha256']:raise ResourceError('wrong ROM')
    for start,end,expected in LOADER_HASHES:
        if sha(rom[start:end])!=expected:raise ResourceError('loader fingerprint mismatch')
    resources={e['rom_offset']:e for e in index['resources']}
    records=[e for e in index['resources'] if e['tag']=='CHAR' and not e['form_count']]
    target=src/'investigation';target.mkdir(parents=True,exist_ok=True)
    backgrounds=[];previews=[]
    table=struct.unpack_from('<26I',rom,0x7AB80)
    for record in records:
        offset=record['rom_offset']
        tiles,palette,layer,palette_offset,layout_offset=standalone_chain(rom,offset)
        if sha(tiles)!=record['payload_sha256']:raise ResourceError('tile payload differs from index')
        bpp=4 if offset in FOUR_BIT_ROOTS else 8
        loader=0x8020600 if bpp==4 else 0x8020510
        probe=LoaderProbe(rom)
        probe.call(loader,[0x2000000,0x8000000+offset,2,0])
        upload=probe.transfers[0]
        if upload!={'size':len(tiles),'source':0x8000000+offset+8,'destination':0x6000000}:raise ResourceError('native tile upload mismatch')
        map_pointer=probe.words(0x2000000+0x920+(28 if bpp==4 else 0),1)[0]
        if bytes(probe.cpu.mem_read(map_pointer,len(layer['data'])))!=layer['data']:raise ResourceError('native background layout mismatch')
        blank=[t for t in probe.transfers if t['destination']==0x6007FC0]
        if len(blank)!=1 or blank[0]['size']!=64:raise ResourceError('native blank tail upload missing')
        if bytes(probe.cpu.mem_read(blank[0]['source'],64))!=bytes(64):raise ResourceError('blank tail not zero')
        # Record the actual BG register after the native loader chose the mode.
        register=0x400000E if bpp==4 else 0x400000C
        control=int.from_bytes(probe.cpu.mem_read(register,2),'little')
        if bool(control&128)!=(bpp==8):raise ResourceError('native BG color mode mismatch')
        expected_palette={'size':32 if bpp==4 else 320,'destination_offset':320 if bpp==4 else 0,
                          'source':0x8000000+palette_offset+8+(320 if bpp==4 else 0)}
        if probe.palettes[0]!=expected_palette:raise ResourceError('native palette upload mismatch')
        directory=f'investigation/backgrounds/{offset:08X}'
        output=src/directory
        details=layer_record(layer,output,directory)
        image=render_standalone(tiles,palette,layer,bpp)
        image.save(output/'image.png');(output/'palette.bin').write_bytes(palette)
        evidence={'loader_address':f'0x{loader:08X}','mode_register':f'0x{register:08X}','mode_value':control,
                  'native_map_byte_exact':True,'tile_upload_byte_exact':True,'explicit_zero_tail':[0x7FC0,64]}
        evidence['palette_upload']=expected_palette
        full_upload=False
        if offset==0x69C9E8:
            # This caller explicitly follows the normal load with a 16-bank PAL upload.
            if rom[0x301E:0x3022]!=bytes.fromhex('00211022'):raise ResourceError('full palette caller arguments differ')
            probe.call(0x80206C0,[0x2000000,0,16,0])
            if probe.palettes[-1]!={'size':512,'destination_offset':0,'source':0x8000000+palette_offset+8}:raise ResourceError('full palette follow-up mismatch')
            evidence['followup_palette_upload']={'caller_address':'0x08003022','loader_address':'0x080206C0',**probe.palettes[-1]}
            full_upload=True
        missing_colors=palette_usage(tiles,layer,bpp,full_upload)
        if offset in FOUR_BIT_ROOTS:evidence['literal_reference']=FOUR_BIT_ROOTS[offset]
        elif offset in EIGHT_BIT_LITERALS:evidence['literal_reference']=EIGHT_BIT_LITERALS[offset]
        slots=[i for i,value in enumerate(table) if value==0x8000000+offset]
        if slots:evidence['background_table_indices']=slots
        if not slots and 'literal_reference' not in evidence:raise ResourceError('background has no traced caller reference')
        if 'literal_reference' in evidence and struct.unpack_from('<I',rom,evidence['literal_reference'])[0]!=0x8000000+offset:raise ResourceError('caller literal differs')
        item={'id':record['id'],'rom_offset':offset,'status':'standalone_tiled_background','bpp':bpp,
              'palette_offset':palette_offset,'layout_offset':layout_offset,'image':directory+'/image.png',
              'width':image.width,'height':image.height,'layer':details,'evidence':evidence,
              'palette_reconstruction':'full_embedded_PAL_not_a_runtime_palette_snapshot',
              'runtime_palette_indices_not_uploaded':missing_colors,
              'official_name':None,'usage_status':'background_loader_verified_story_role_unverified'}
        backgrounds.append(item);previews.append((f'{offset:08X} / {bpp}bpp',image))
    scenes=read(src/'scenes/manifest.json')['scenes']
    partial=[]
    for scene in scenes:
        if scene['kind']!='partial_update':continue
        layers=[]
        parsed_all=[]
        probe=LoaderProbe(rom)
        for update in scene['updates']:
            parsed=parse_layout(rom,update['layout_offset'])
            parsed_all+=parsed
            for layer in parsed:
                directory=f"investigation/partial/scene_{scene['scene_id']:03d}/layer_{len(layers):02d}_{layer['name']}"
                layers.append(layer_record(layer,src/directory,directory))
            probe.call(0x801E3F0,[0x2000000,0x8000000+update['layout_offset'],0,0])
        # 0x0801E3F0 uses context+0xC68. BG0 map/attribute slots are
        # +0x100/+0x114; BG1 slots are +0x70/+0x84, three slots each.
        slots=Counter()
        for layer in layers:
            base=0x2000000+0xC68
            map_field,attribute_field=(0x100,0x114) if layer['name']=='BG0' else (0x70,0x84)
            slot=slots[layer['name']];slots[layer['name']]+=1
            if slot>=3:raise ResourceError('more than three incremental slots')
            pointer=probe.words(base+map_field+slot*4,1)[0]
            if not 0x2100000<=pointer<0x2700000:raise ResourceError(f"partial scene {scene['scene_id']} layer {layer['name']} slot {slot}: unexpected pointer {pointer:08X}")
            expected=(src/layer['map_file']).read_bytes()
            if bytes(probe.cpu.mem_read(pointer,len(expected)))!=expected:raise ResourceError('partial native map mismatch')
            for attribute in layer['attributes']:
                pointer=probe.words(base+attribute_field+slot*4,1)[0]
                expected=(src/attribute['file']).read_bytes()
                if attribute.get('implicit_last_zero'):expected+=b'\0'
                if bytes(probe.cpu.mem_read(pointer,len(expected)))!=expected:raise ResourceError('partial native attribute mismatch')
            layer['empty_context_buffer_slot']=slot
            layer['native_map_and_attributes_byte_exact']=True
        partial.append({'id':f"rom.scene.{scene['scene_id']:03d}",'selector_id':scene['scene_id'],
                        'status':'layout_and_attribute_buffers_resolved','layers':layers,
                        'predecessor_scene':None,'placement':None,'palette':'inherited_not_identified','tile_banks':'inherited_not_identified',
                        'buffer_semantics':'append_to_first_free_slot_not_in_place_patch',
                        'native_loader_verified':True,'next_action':'trace callers selecting buffer variants and placement; do not choose numerically previous scene'})
        partial[-1]['consumer_verification']=verify_patch_consumer(rom,scene,parsed_all)
        partial[-1]['consumer_contract']={'loader_address':'0x0801E418','r1':'auxiliary_variant_slot','r2':'destination_x_in_tiles','r3':'destination_y_in_tiles',
                                         'base_context_offset':0xB48,'auxiliary_context_offset':0xC68,
                                         'attributes':'packed nibbles copied in bytes; tested even x and even patch widths',
                                         'clipping':'not observed in native function; validate bounds before applying in Windows'}
    # Preserve every base layer separately: the historical preview overwrote repeated names.
    repeated=[]
    for scene in scenes:
        if scene['kind']!='base_scene':continue
        layers=parse_layout(rom,scene['layout_offset'])
        counts=Counter(l['name'] for l in layers)
        if max(counts.values(),default=0)>1:
            vram,known,_=load_banks(rom,scene['banks'])
            _,palette,_=chunk(rom,scene['palette_offset'])
            slots=Counter();details=[];rendered={}
            for layer in layers:
                slot=slots[layer['name']];slots[layer['name']]+=1
                directory=f"investigation/variants/scene_{scene['scene_id']:03d}/{layer['name']}_{slot}"
                details.append(layer_record(layer,src/directory,directory))
                image,missing=render_layer(vram,known,palette,layer['data'],layer['width'],layer['height'])
                if missing:raise ResourceError('variant has missing tile bank')
                image.save(src/directory/'image.png');details[-1]['image']=directory+'/image.png'
                rendered[layer['name'],slot]=image
            variants=[]
            for slot in range(counts['BG0']):
                image=rendered['BG0',slot].copy()
                if ('BG1',slot) in rendered:image.alpha_composite(rendered['BG1',slot])
                name=f"investigation/variants/scene_{scene['scene_id']:03d}/paired_{slot}.png"
                image.save(src/name);variants.append(name)
            repeated.append({'id':f"rom.scene.{scene['scene_id']:03d}",'layer_counts':dict(counts),
                             'layers':details,'paired_preview_images':variants,'pairing_status':'same_slot_preview_not_verified_runtime_selection',
                             'warning':'historical composite and named PNGs show the last same-name buffer, not a verified default variant'})
    for start in range(0,len(previews),12):
        group=previews[start:start+12];sheet=Image.new('RGB',(4*272,((len(group)+3)//4)*288),(32,36,44));draw=ImageDraw.Draw(sheet)
        for n,(label,image) in enumerate(group):
            x,y=n%4*272,n//4*288;sheet.paste(image,(x,y),image);draw.text((x+4,y+260),label,fill='white')
        sheet.save(target/f'backgrounds-{start//12:02d}.png')
    data={'schema_version':1,'rom_sha256':sha(rom),'original_index_sha256':digest(root/'art/library/original-index.json'),
          'method':'isolated original Thumb loaders; real parsing/LZSS/memcpy; allocator/free and DMA queue stubbed; no full GBA execution',
          'loader_regions':[{'start':start,'end':end,'sha256':expected} for start,end,expected in LOADER_HASHES],
          'summary':{'resolved_backgrounds':len(backgrounds),'four_bit_backgrounds':sum(b['bpp']==4 for b in backgrounds),
                     'eight_bit_backgrounds':sum(b['bpp']==8 for b in backgrounds),'incremental_scenes':len(partial),
                     'backgrounds_using_inherited_palette_indices':sum(bool(b['runtime_palette_indices_not_uploaded']) for b in backgrounds),
                     'incremental_layers':sum(len(s['layers']) for s in partial),'base_entries_with_variant_buffers':len(repeated),
                     'patch_consumer_variant_cases':sum(len(s['consumer_verification']) for s in partial)},
          'backgrounds':backgrounds,'partial_scenes':partial,'base_variant_warnings':repeated,
          'limitations':['Incremental predecessor, buffer selection, placement and inherited graphics/palette are unverified.',
                         'Image composition reproduces tile structure, not scrolling, blending or a gameplay screenshot.',
                         'Official names and story roles require separate evidence.']}
    return data


def validate(root,data):
    index=read(root/'art/library/original-index.json')
    expected={e['id'] for e in index['resources'] if e['tag']=='CHAR' and not e['form_count']}
    if data['rom_sha256']!=index['rom_sha256'] or data['original_index_sha256']!=digest(root/'art/library/original-index.json'):raise ValueError('stale investigation')
    if {b['id'] for b in data['backgrounds']}!=expected or len(data['backgrounds'])!=len(expected):raise ValueError('background coverage mismatch')
    if {s['id'] for s in data['partial_scenes']}!={s['id'] for s in index['scenes'] if s['kind']=='partial_update'}:raise ValueError('partial coverage mismatch')
    resources={e['rom_offset']:e for e in index['resources']}
    def check_layer(layer):
        original=resources[layer['map_offset']]
        if original['tag']!='MAPS' or original['payload_sha256']!=layer['map_sha256']:raise ValueError('layout source/hash mismatch')
        for attribute in layer['attributes']:
            original=resources[attribute['rom_offset']]
            if original['tag']!='ATTS' or original['payload_sha256']!=attribute['sha256']:raise ValueError('attribute source/hash mismatch')
    for scene in data['partial_scenes']:
        if scene['predecessor_scene'] is not None or scene['placement'] is not None:raise ValueError('unverified incremental predecessor/placement')
        if not scene['native_loader_verified'] or not scene['layers']:raise ValueError('partial native verification missing')
        cases=scene['consumer_verification']
        if not cases or not all(c['map_and_attribute_destination_byte_exact'] for c in cases):raise ValueError('patch consumer verification missing')
        for layer in scene['layers']:
            check_layer(layer)
            if not layer['native_map_and_attributes_byte_exact'] or not 0<=layer['empty_context_buffer_slot']<3:raise ValueError('partial slot mismatch')
    for b in data['backgrounds']:
        check_layer(b['layer'])
        if b['bpp'] not in (4,8) or not b['evidence']['native_map_byte_exact']:raise ValueError('background evidence missing')


def validate_semantics(root,data):
    try:
        from .prepare_demo_assets import SPRITES
    except ImportError:
        from prepare_demo_assets import SPRITES
    index=read(root/'art/library/original-index.json')
    sources={e['id']:e for e in index['resources']}
    if data['rom_sha256']!=index['rom_sha256']:raise ValueError('semantic review wrong ROM')
    if len({e['id'] for e in data['entries']})!=len(data['entries']):raise ValueError('duplicate semantic review')
    for entry in data['entries']:
        source=sources[entry['id']]
        if entry['payload_sha256']!=source['payload_sha256'] or entry['source_form_count']!=source['form_count']:raise ValueError('stale semantic review')
        if entry['official_name'] is not None or entry['original_story_role'] is not None:raise ValueError('official identity requires new evidence schema')
        if SPRITES[entry['demo_role']]!=source['rom_offset']:raise ValueError('incorrect demo role association')
        forms=[i for subset in entry['form_subsets'] for i in subset['forms']]
        if sorted(forms)!=list(range(source['form_count'])):raise ValueError('semantic form coverage mismatch')
        if any(subset['runtime_action_id'] is not None for subset in entry['form_subsets']):raise ValueError('visual subset is not a runtime action')


def report(data):
    s=data['summary']
    lines=['# 原素材缺口调查','',f"原先未解释的 {s['resolved_backgrounds']} 个 CHAR 已确认是独立图块背景：{s['four_bit_backgrounds']} 个 4bpp、{s['eight_bit_backgrounds']} 个 8bpp，均有自己的 PAL 和 BG0/MAPS，没有人物 FORM 是正常结构。",'',
           '后续事件关联与坐标已整理至 [SCENE-EVENTS.md](SCENE-EVENTS.md)，对应预览和 Windows 接入约定见 [SCENE-STATES.md](SCENE-STATES.md)。下文保留加载机制调查，运行时触发条件仍待验证。',
           '执行原 ROM 的加载函数，逐字节核对布局，并捕获实际图块上传、清零尾块和背景颜色模式；分配器、释放和 DMA 排队接口由隔离桩代替。不是完整硬件或实际游戏画面验证。',
           f"预览使用各资源自带 PAL。常规 8bpp 加载器上传前 160 色，4bpp 上传第 10 色板组；光芒背景 0069C9E8 的调用方随后通过 0x080206C0 上传全部 256 色，该调用也已执行核对。计入已确认的后续调用后，仍依赖未上传颜色的背景为 {s['backgrounds_using_inherited_palette_indices']} 个。预览仍不是实际游戏截图。",'',
           '## 增量入口','',f"{s['incremental_scenes']} 个入口共 {s['incremental_layers']} 个图层的布局和属性已展开，并与原加载器的 RAM 结果逐字节比对。",'',
           '加载函数把 BG0/BG1 数据放入辅助上下文（主对象 +0xC68）的第一个空闲缓冲槽，每层最多三槽；此时尚未修改主地图（上下文 +0xB48）。槽位记录以空上下文执行为基准，实际槽位受已有状态影响。',
           f"后续 0x0801E418 才把选定槽位逐行复制进主地图：r1=槽号，r2/r3=目标图块 X/Y。已对所有 25 个入口的全部槽位进行 {s['patch_consumer_variant_cases']} 次隔离执行，在合成 96×96 主地图的 (2,4) 位置，布局和打包属性的整个目标缓冲区与独立矩形模型一致，区域外字节保持不变。这是验证调用参数，不是恢复真实剧情坐标。",
           '属性按两个图块一字节复制，本轮验证偶数 X 与偶数补丁宽度；尚未验证奇数对齐。原复制函数未观察到边界裁切，Windows 接入应先检查坐标、尺寸、槽号和属性对齐，越界不得直接拷贝。',
           '这些入口没有加载新的 CHRB 图块库和色板。真实主地图、事件中的槽号和放置坐标仍须追踪调用方，不能按场景编号相邻来认定。尚未输出猜测的整图。','',
           '## 新发现的预览限制','',f"{s['base_entries_with_variant_buffers']} 个基础场景入口包含重复的 BG0/BG1 缓冲组。旧预览按同名文件保存时只保留最后一组；该组合不能认作已确认的默认状态。本轮逐缓冲槽保存图层，并提供同槽配对预览；运行时如何选择仍待确认。",'',
           '## 背景清单','', '| 稳定 ID | 色深 | 图块库/背景表位置 |','|---|---:|---|']
    for b in data['backgrounds']:
        lines.append(f"| `{b['id']}` | {b['bpp']} | {b['evidence'].get('background_table_indices','独立调用')} |")
    lines+=['','## 增量清单','','| 场景 ID | 图层与尺寸（图块） |','|---|---|']
    for scene in data['partial_scenes']:
        lines.append(f"| `{scene['id']}` | "+', '.join(f"{l['name']}[{l['empty_context_buffer_slot']}] {l['width']}×{l['height']}" for l in scene['layers'])+' |')
    lines+=['','机器可读证据：[original-investigation.json](original-investigation.json)。图片与布局在整理包的 `investigation/` 下。','']
    return '\n'.join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--src',type=Path);parser.add_argument('--rom',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=args.root.resolve();path=root/'art/library/original-investigation.json'
    if args.check:
        data=read(path);validate(root,data)
        validate_semantics(root,read(root/'art/library/semantic-reviews.json'))
        if (path.parent/'INVESTIGATION.md').read_text(encoding='utf-8')!=report(data):raise ValueError('stale investigation report')
    else:
        if args.src is None or args.rom is None:parser.error('--src and --rom required')
        data=investigate(root,args.src,args.rom.read_bytes());validate(root,data)
        text=json.dumps(data,ensure_ascii=False,indent=2)+'\n';path.write_text(text,encoding='utf-8');(args.src/'investigation/manifest.json').write_text(text,encoding='utf-8');(path.parent/'INVESTIGATION.md').write_text(report(data),encoding='utf-8')
    print('ORIGINAL_INVESTIGATION: PASSED '+json.dumps(data['summary'],sort_keys=True))
    return 0


if __name__=='__main__':raise SystemExit(main())
