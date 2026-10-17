#!/usr/bin/env python3
"""Extract initial-name glyphs and compare expansion with the native renderer."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from PIL import Image,ImageDraw
try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe

BASE=0x7FBA00
STRIDE=36

def glyph_offset(token):
    # Native signed 16-bit arithmetic after subtracting the control-code bias.
    index=((token-16+32768)&65535)-32768
    return BASE+index*STRIDE

def expand(raw,mode):
    if len(raw)!=36 or mode not in (0,1):raise ValueError('invalid glyph input')
    result=bytearray()
    for b in raw:
        pixels=[(b>>s)&3 for s in (6,4,2,0)]
        if mode==0:pixels=[v or 9 for v in pixels]
        result.extend(struct.pack('<H',sum(v<<(i*4) for i,v in enumerate(pixels))))
    return bytes(result)

def render(raw):
    # Diagnostic palette only: original runtime palette is not established here.
    palette=[(255,255,255,0),(0,0,0,255),(100,100,100,255),(180,180,180,255)]
    image=Image.new('RGBA',(12,12))
    for k,b in enumerate(raw):
        for n in range(4):image.putpixel((k%3*4+n,k//3),palette[(b>>(6-n*2))&3])
    return image

def build(root,rom,src):
    people=read(root/'art/library/initial-characters.json')
    if hashlib.sha256(rom).hexdigest()!=people['rom_sha256']:raise ValueError('ROM mismatch')
    p=LoaderProbe(rom);target=src/'name-glyphs';target.mkdir(parents=True,exist_ok=True)
    tokens=sorted({v for e in people['entries'] for v in e['name_token_units']});glyphs=[]
    for token in tokens:
        p.call(0x80384E4,[token]);offset=p.cpu.reg_read(p.regs[0])-0x8000000
        if offset!=glyph_offset(token) or not 0<=offset<=len(rom)-36:raise ValueError('native glyph address mismatch')
        raw=rom[offset:offset+36];stem=f'name-glyphs/glyph-{token:04X}';(src/(stem+'.bin')).write_bytes(raw)
        outputs=[]
        for mode in (0,1):
            p.cpu.mem_write(0x2004000,b'\xA5'*80)
            p.call(0x8043C84,[0,offset+0x8000000,0x2004000,mode])
            actual=bytes(p.cpu.mem_read(0x2004000,72))
            if actual!=expand(raw,mode) or bytes(p.cpu.mem_read(0x2004048,8))!=b'\xA5'*8:raise ValueError('native glyph expansion mismatch')
            name=stem+f'-mode-{mode}.bin';(src/name).write_bytes(actual)
            outputs.append(dict(mode=mode,file=name,sha256=hashlib.sha256(actual).hexdigest()))
        render(raw).save(src/(stem+'.png'))
        glyphs.append(dict(token=token,rom_offset=offset,raw_hex=raw.hex(),raw_file=stem+'.bin',image=stem+'.png',native_expansions=outputs))
    names=[];sheet=Image.new('RGB',(640,17*32+24),'#eee');draw=ImageDraw.Draw(sheet)
    for e in people['entries']:
        name=Image.new('RGBA',(len(e['name_token_units'])*12,12))
        for j,token in enumerate(e['name_token_units']):name.paste(render(rom[glyph_offset(token):glyph_offset(token)+36]),(j*12,0))
        path=f'name-glyphs/slot-{e["slot_id"]:02d}-name.png';name.save(src/path)
        x=e['slot_id']//17*320;y=24+e['slot_id']%17*32;draw.text((x,y),str(e['slot_id']),fill='black')
        enlarged=name.resize((name.width*2,24),Image.Resampling.NEAREST);sheet.paste(enlarged,(x+30,y),enlarged)
        names.append(dict(slot_id=e['slot_id'],name_string_id=e['name_string_id'],name_token_units=e['name_token_units'],image=path,unicode_transcription=None))
    sheet.save(target/'names-contact-sheet.png')
    return dict(schema_version=1,rom_sha256=people['rom_sha256'],initial_characters_sha256=digest(root/'art/library/initial-characters.json'),
        contract=dict(address_function=0x80384E4,expansion_function=0x8043C84,font_base_rom_offset=BASE,token_bias=16,glyph_stride=36,
            width=12,height=12,bits_per_pixel=2,pixel_order='row_major_high_bits_first',
            native_mode_zero_replaces_zero_with=9,native_mode_one_preserves_zero=True,
            runtime_palette_verified=False,diagnostic_palette=True,complete_font_extent_verified=False,
            full_unicode_mapping_verified=False,scope='only distinct glyphs referenced by the 33 initialized slot names'),
        code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in [(0x384E4,0x38504),(0x43C84,0x43CF8)]],
        summary=dict(names=len(names),distinct_glyphs=len(glyphs),native_address_cases=len(glyphs),native_expansion_cases=2*len(glyphs),unicode_names_transcribed=0),glyphs=glyphs,names=names)

def validate(root,data):
    people=read(root/'art/library/initial-characters.json');c=data['contract']
    if data['schema_version']!=1 or data['rom_sha256']!=people['rom_sha256'] or data['initial_characters_sha256']!=digest(root/'art/library/initial-characters.json'):raise ValueError('stale name glyph source')
    if (c['font_base_rom_offset'],c['token_bias'],c['glyph_stride'],c['width'],c['height'],c['bits_per_pixel'],c['pixel_order'])!=(BASE,16,36,12,12,2,'row_major_high_bits_first'):raise ValueError('unsupported glyph format')
    expected=sorted({v for e in people['entries'] for v in e['name_token_units']})
    if [g['token'] for g in data['glyphs']]!=expected:raise ValueError('glyph coverage mismatch')
    for g in data['glyphs']:
        raw=bytes.fromhex(g['raw_hex'])
        if len(raw)!=36 or g['rom_offset']!=glyph_offset(g['token']):raise ValueError('glyph address mismatch')
        if [e['mode'] for e in g['native_expansions']]!=[0,1]:raise ValueError('native mode coverage mismatch')
        for e in g['native_expansions']:
            if hashlib.sha256(expand(raw,e['mode'])).hexdigest()!=e['sha256']:raise ValueError('glyph expansion mismatch')
    if [n['slot_id'] for n in data['names']]!=list(range(33)):raise ValueError('name coverage mismatch')
    for n,e in zip(data['names'],people['entries']):
        if n['name_token_units']!=e['name_token_units'] or n['name_string_id']!=e['name_string_id'] or n['unicode_transcription'] is not None:raise ValueError('unverified name transcription')
    if any(c[k] for k in ('runtime_palette_verified','complete_font_extent_verified','full_unicode_mapping_verified')):raise ValueError('unsupported font scope')
    size=len(expected)
    if data['summary']!=dict(names=33,distinct_glyphs=size,native_address_cases=size,native_expansion_cases=size*2,unicode_names_transcribed=0):raise ValueError('stale glyph summary')

def report(data):
    s=data['summary']
    return f'''# 初始化姓名原字形

33 个初始化槽的姓名已还原为原字形图片，共涉及 {s['distinct_glyphs']} 个不同字形。

- 原字形地址函数 0x080384E4：以 ROM 0x007FBA00 为基址，对令牌减 16 后按有符号 16 位计算，再乘 36。这里没有压缩头，保存的是直接像素数据。
- 原展开函数 0x08043C84：每字形 36 字节，12×12、2 位像素，每字节从高到低读取四个像素；展开为 72 字节的 4 位索引。
- 两种原参数分支均已执行并与独立解码逐字节比较，共 {s['native_expansion_cases']} 次。参数 0 将零像素替换成索引 9，参数 1 保留零值；输出缓冲区尾部保护字节未改变。
- 原始 36 字节、两种原展开结果、单字图片和 33 张姓名图片均收入完整整理包的 name-glyphs 目录。

预览使用诊断灰度色板；原运行时色板尚未核对。姓名图可读不等于已获得 Unicode 编码表；人工转录另行核对，本批不写入猜测姓名。完整字库范围、其他文本及全部字形仍待清点。

打开完整整理包 name-glyphs/index.html 查看原图与编码，也可查看 names-contact-sheet.png 总览。机器证据见 [name-glyphs.json](name-glyphs.json)。
'''

def preview(src,data):
    rows=''.join(f'<tr><td>{n["slot_id"]}</td><td><img src="{Path(n["image"]).name}" width="{len(n["name_token_units"])*36}" height="36"></td><td>{" ".join(f"{v:04X}" for v in n["name_token_units"])}</td></tr>' for n in data['names'])
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>初始化姓名原字形</title><style>body{font:16px sans-serif;padding:24px;background:#eee}img{image-rendering:pixelated}td{padding:8px;border-bottom:1px solid #bbb}</style><h1>初始化姓名原字形</h1><p><a href="../index.html">返回素材库</a> · <a href="../NAME-GLYPHS.md">格式与证据</a> · <a href="../initial-characters/index.html">人物三类图形对照</a></p><p>诊断色板；保留原像素。Unicode 转录与完整字库范围尚待核对。</p><table>'+rows+'</table></html>'
    target=src/'name-glyphs';(target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/name-glyphs.json'
    data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('NAME-GLYPHS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale glyph report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('NAME-GLYPHS.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('NAME_GLYPHS: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
