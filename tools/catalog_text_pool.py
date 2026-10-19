#!/usr/bin/env python3
"""Inventory the translated token pool and referenced glyph candidates."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
from PIL import Image
try:
    from .catalog_people_ui import read,digest
    from .catalog_name_glyphs import glyph_offset,expand,render
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_name_glyphs import glyph_offset,expand,render
    from investigate_original_gaps import LoaderProbe

TABLE=0x57782C
TABLE_CANDIDATE_ROWS=4534
POOL_START=0x823C18
POOL_END=0x876BF8

def sha(raw):return hashlib.sha256(raw).hexdigest()

def token_units(raw):
    if len(raw)%2:raise ValueError('unaligned token string')
    return list(struct.unpack('<'+'H'*(len(raw)//2),raw))

def read_string(rom,offset):
    if offset%2 or not POOL_START<=offset<POOL_END:raise ValueError('string outside translated pool')
    units=[]
    for address in range(offset,min(offset+2048,POOL_END),2):
        v=struct.unpack_from('<H',rom,address)[0]
        if not v:return units
        units.append(v)
    raise ValueError('unterminated pool string')

def native_call(p,address,args):
    for reg,value in zip(p.regs,list(args)+[0]*4):p.cpu.reg_write(reg,value)
    p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
    p.cpu.emu_start(address|1,0x3000000,count=20000)
    if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError('native text/glyph probe did not return')
    return p.cpu.reg_read(p.regs[0])

def build(root,rom,src):
    names=read(root/'art/library/name-glyphs.json')
    if sha(rom)!=names['rom_sha256']:raise ValueError('ROM mismatch')
    p=LoaderProbe(rom);target=src/'text-pool';target.mkdir(parents=True,exist_ok=True)
    rows=[];counts=Counter();ranges=[]
    for i in range(TABLE_CANDIDATE_ROWS):
        pointer=struct.unpack_from('<I',rom,TABLE+i*4)[0]
        if native_call(p,0x8038588,[i])!=pointer:raise ValueError('native string pointer mismatch')
        off=pointer-0x8000000
        row=dict(string_id=i,table_rom_offset=TABLE+i*4,pointer_rom_offset=off)
        if POOL_START<=off<POOL_END:
            tokens=read_string(rom,off);raw=b''.join(struct.pack('<H',v) for v in tokens)
            row.update(status='translated_pool_token_string',tokens_hex=raw.hex(),token_count=len(tokens),raw_sha256=sha(raw+b'\0\0'))
            counts.update(tokens);ranges.append((off,off+len(raw)+2))
        else:row.update(status='outside_translated_pool_uninterpreted')
        rows.append(row)
    if min(a for a,b in ranges)!=POOL_START or max(b for a,b in ranges)!=POOL_END:raise ValueError('pool bounds mismatch')
    tokens=sorted(v for v in counts if v>=16);glyphs=[];raws=bytearray();expanded=[bytearray(),bytearray()]
    atlas=Image.new('RGBA',(32*12,((len(tokens)+31)//32)*12))
    for i,token in enumerate(tokens):
        off=glyph_offset(token)
        if not 0x7FBA00<=off<=POOL_START-36:raise ValueError('candidate glyph overlaps text pool')
        if native_call(p,0x80384E4,[token])!=0x8000000+off:raise ValueError('native glyph address mismatch')
        raw=rom[off:off+36];raws.extend(raw);checks=[]
        for mode in (0,1):
            p.cpu.mem_write(0x2004000,b'\xA5'*80)
            native_call(p,0x8043C84,[0,off+0x8000000,0x2004000,mode])
            actual=bytes(p.cpu.mem_read(0x2004000,72))
            if actual!=expand(raw,mode) or bytes(p.cpu.mem_read(0x2004048,8))!=b'\xA5'*8:raise ValueError('native candidate glyph expansion mismatch')
            expanded[mode].extend(actual);checks.append(sha(actual))
        atlas.paste(render(raw),(i%32*12,i//32*12))
        glyphs.append(dict(token=token,rom_offset=off,binary_offset=i*36,raw_hex=raw.hex(),occurrences_in_pool=counts[token],native_expansion_sha256=checks,atlas_xy=[i%32*12,i//32*12]))
    blobs={'translated-pool.bin':rom[POOL_START:POOL_END],'pointer-candidates.bin':rom[TABLE:TABLE+TABLE_CANDIDATE_ROWS*4],
        'glyph-candidates-2bpp.bin':bytes(raws),'glyph-candidates-mode-0.bin':bytes(expanded[0]),'glyph-candidates-mode-1.bin':bytes(expanded[1])}
    for name,raw in blobs.items():(target/name).write_bytes(raw)
    atlas.save(target/'glyph-atlas.png')
    selected=[r for r in rows if r['status']=='translated_pool_token_string']
    return dict(schema_version=1,rom_sha256=names['rom_sha256'],name_glyphs_sha256=digest(root/'art/library/name-glyphs.json'),
        contract=dict(pointer_table_rom_offset=TABLE,candidate_table_rows=TABLE_CANDIDATE_ROWS,table_declared_count_verified=False,
            first_following_word=struct.unpack_from('<I',rom,TABLE+TABLE_CANDIDATE_ROWS*4)[0],
            translated_pool_rom_start=POOL_START,translated_pool_rom_end=POOL_END,string_terminator=0,string_unit_bits=16,
            control_threshold=16,control_semantics_verified=False,all_noncontrol_units_are_runtime_drawn_glyphs=False,
            complete_font_extent_verified=False,complete_game_text_coverage_verified=False,full_unicode_mapping_verified=False,
            runtime_palette_verified=False,preview_executes_control_codes=False,
            scope='candidate pointer span; only pointers into the observed translated token pool are decoded'),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in [(0x38588,0x38598),(0x384E4,0x38504),(0x43C84,0x43CF8)]],
        blobs=[dict(file='text-pool/'+name,size=len(raw),sha256=sha(raw)) for name,raw in blobs.items()],
        summary=dict(candidate_pointer_rows=len(rows),native_pointer_cases=len(rows),translated_pool_entries=len(selected),
            external_pointer_entries=len(rows)-len(selected),distinct_pool_string_offsets=len({r['pointer_rom_offset'] for r in selected}),
            token_units=sum(r['token_count'] for r in selected),glyph_candidates=len(glyphs),native_glyph_address_cases=len(glyphs),
            native_glyph_expansion_cases=len(glyphs)*2,highest_observed_token=max(tokens),max_referenced_glyph_end=max(g['rom_offset']+36 for g in glyphs)),
        control_token_counts=[dict(token=v,occurrences=n) for v,n in sorted(counts.items()) if v<16],entries=rows,glyphs=glyphs)

def validate(root,data):
    names=read(root/'art/library/name-glyphs.json');c=data['contract']
    if data['schema_version']!=1 or data['rom_sha256']!=names['rom_sha256'] or data['name_glyphs_sha256']!=digest(root/'art/library/name-glyphs.json'):raise ValueError('stale text pool source')
    if (c['pointer_table_rom_offset'],c['candidate_table_rows'],c['translated_pool_rom_start'],c['translated_pool_rom_end'],c['control_threshold'])!=(TABLE,TABLE_CANDIDATE_ROWS,POOL_START,POOL_END,16):raise ValueError('unsupported text pool bounds')
    for field in ('table_declared_count_verified','control_semantics_verified','all_noncontrol_units_are_runtime_drawn_glyphs','complete_font_extent_verified','complete_game_text_coverage_verified','full_unicode_mapping_verified','runtime_palette_verified','preview_executes_control_codes'):
        if c[field]:raise ValueError('unsupported text/font scope')
    if [e['string_id'] for e in data['entries']]!=list(range(TABLE_CANDIDATE_ROWS)):raise ValueError('pointer candidate coverage mismatch')
    counts=Counter();ranges=[];selected=[]
    for e in data['entries']:
        off=e['pointer_rom_offset']
        if e['table_rom_offset']!=TABLE+e['string_id']*4:raise ValueError('pointer row mismatch')
        if e['status']=='translated_pool_token_string':
            raw=bytes.fromhex(e['tokens_hex']);tokens=token_units(raw)
            if 0 in tokens or len(tokens)!=e['token_count'] or sha(raw+b'\0\0')!=e['raw_sha256']:raise ValueError('token string mismatch')
            if off%2 or not POOL_START<=off<off+len(raw)+2<=POOL_END:raise ValueError('string outside pool')
            counts.update(tokens);ranges.append((off,off+len(raw)+2));selected.append(e)
        elif e['status']!='outside_translated_pool_uninterpreted' or POOL_START<=off<POOL_END or 'tokens_hex' in e:raise ValueError('external pointer must stay uninterpreted')
    if min(a for a,b in ranges)!=POOL_START or max(b for a,b in ranges)!=POOL_END:raise ValueError('pool endpoint mismatch')
    ordered=sorted(selected,key=lambda e:e['pointer_rom_offset']);cursor=POOL_START;pool=bytearray()
    for e in ordered:
        if e['pointer_rom_offset']!=cursor:raise ValueError('pool strings overlap or leave an unexplained gap')
        raw=bytes.fromhex(e['tokens_hex'])+b'\0\0';pool.extend(raw);cursor+=len(raw)
    pointer_bytes=b''.join(struct.pack('<I',e['pointer_rom_offset']+0x8000000) for e in data['entries'])
    for name,raw in [('translated-pool.bin',pool),('pointer-candidates.bin',pointer_bytes)]:
        blob=next(b for b in data['blobs'] if b['file']=='text-pool/'+name)
        if blob['size']!=len(raw) or blob['sha256']!=sha(raw):raise ValueError('text/pointer blob mismatch')
    expected=sorted(t for t in counts if t>=16)
    if [g['token'] for g in data['glyphs']]!=expected:raise ValueError('candidate glyph coverage mismatch')
    raws=bytearray();expanded=[bytearray(),bytearray()]
    for i,g in enumerate(data['glyphs']):
        raw=bytes.fromhex(g['raw_hex']);raws.extend(raw)
        if len(raw)!=36 or g['rom_offset']!=glyph_offset(g['token']) or g['binary_offset']!=i*36 or g['atlas_xy']!=[i%32*12,i//32*12] or g['occurrences_in_pool']!=counts[g['token']]:raise ValueError('candidate glyph mismatch')
        for mode in (0,1):
            out=expand(raw,mode);expanded[mode].extend(out)
            if sha(out)!=g['native_expansion_sha256'][mode]:raise ValueError('candidate glyph expansion mismatch')
    for name,raw in [('glyph-candidates-2bpp.bin',raws),('glyph-candidates-mode-0.bin',expanded[0]),('glyph-candidates-mode-1.bin',expanded[1])]:
        blob=next(b for b in data['blobs'] if b['file']=='text-pool/'+name)
        if blob['size']!=len(raw) or blob['sha256']!=sha(raw):raise ValueError('candidate glyph blob mismatch')
    controls=[dict(token=v,occurrences=n) for v,n in sorted(counts.items()) if v<16]
    if data['control_token_counts']!=controls:raise ValueError('control token counts mismatch')
    size=len(expected);summary=dict(candidate_pointer_rows=len(data['entries']),native_pointer_cases=len(data['entries']),translated_pool_entries=len(selected),external_pointer_entries=len(data['entries'])-len(selected),distinct_pool_string_offsets=len({r['pointer_rom_offset'] for r in selected}),token_units=sum(e['token_count'] for e in selected),glyph_candidates=size,native_glyph_address_cases=size,native_glyph_expansion_cases=size*2,highest_observed_token=max(expected),max_referenced_glyph_end=max(g['rom_offset']+36 for g in data['glyphs']))
    if data['summary']!=summary:raise ValueError('stale text pool summary')

def report(data):
    s=data['summary'];return f'''# 汉化文本池与字形候选

从字符串指针候选区逐项调用原查询函数，保留 {s['candidate_pointer_rows']} 行候选；其中 {s['translated_pool_entries']} 项指向观察到的汉化 16 位令牌区，{s['external_pointer_entries']} 项位于区外，保持未解释。

- 指针候选区：ROM 0x0057782C 起。0x08038588 的返回值与这批 {s['native_pointer_cases']} 行逐项一致；候选区长度不等于已证实的运行时字符串总数。
- 汉化令牌池：ROM 0x00823C18–0x00876BF8（右开），按原零结尾、16 位单元保存，包含 {s['token_units']} 个非终止单元。区外指针不按该格式强行解码。
- 单元值小于 16 的项目单独统计，控制语义未确认；其他单元形成 {s['glyph_candidates']} 个字形候选。可能包含控制参数，不能把候选数量直接当作运行时实际字库数量。
- 每个候选均调用原地址函数与两种展开分支，共 {s['native_glyph_expansion_cases']} 次字形展开比较；原 2 位数据、两种 4 位展开数据集中保存为二进制表，不生成数千份重复快照。
- 最大观察令牌为 0x{s['highest_observed_token']:04X}，对应引用字形范围结束于 0x{s['max_referenced_glyph_end']:08X}；这是观察范围，不代表完整字库的物理边界。

完整整理包 text-pool/index.html 可按字符串编号与原令牌筛选，并用原字形图集查看候选排版。该预览固定换行，不执行控制码，也不推定对白归属或剧情可达性。色板为诊断灰度，尚未恢复完整 Unicode 映射。

机器证据见 [text-pool.json](text-pool.json)。后续应逐个验证控制码参数、检查区外字符串与其他字库、追踪文本调用场景。
'''

def preview(src,data):
    target=src/'text-pool'
    payload=json.dumps(dict(entries=data['entries'],glyphs=[dict(token=g['token'],atlas_xy=g['atlas_xy']) for g in data['glyphs']]),ensure_ascii=False).replace('<','\\u003c')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>汉化文本原字形核对</title><style>body{font:16px sans-serif;padding:24px;background:#eee}canvas{image-rendering:pixelated;max-width:100%;background:white}textarea{width:95%;height:130px}select,input,button{padding:8px}pre{white-space:pre-wrap}</style><h1>汉化文本原字形核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../TEXT-POOL.md">证据与范围</a> · <a href="glyph-atlas.png">字形候选图集</a></p><p>候选排版：按固定宽度换行，红框代表未执行的控制单元；区外指针保持未解释。字形候选可能包含控制参数，尚未形成完整 Unicode 表。</p><label>字符串编号或原令牌 <input id="query" type="search"></label><button id="prev">上一项</button><select id="entry"></select><button id="next">下一项</button><p id="count"></p><p id="info"></p><canvas id="canvas"></canvas><p>原始 16 位令牌：</p><textarea id="raw" readonly></textarea><script type="application/json" id="data">'''+payload+'''</script><script>
const data=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id),glyphs=new Map(data.glyphs.map(g=>[g.token,g.atlas_xy])),atlas=new Image();let filtered=[];
function tokens(e){const hex=e.tokens_hex||'';return Array.from({length:hex.length/4},(_,i)=>parseInt(hex.slice(i*4+2,i*4+4)+hex.slice(i*4,i*4+2),16))}
function draw(){const e=filtered[$('entry').selectedIndex];if(!e)return;const units=tokens(e);$('info').textContent=`字符串 ${e.string_id} · ROM 0x${e.pointer_rom_offset.toString(16).toUpperCase()} · ${e.status}`;$('raw').value=units.map(t=>t.toString(16).toUpperCase().padStart(4,'0')).join(' ');const canvas=$('canvas');canvas.width=40*12;canvas.height=Math.max(12,Math.ceil(units.length/40)*12);const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);for(let i=0;i<units.length;i++){const x=i%40*12,y=Math.floor(i/40)*12,pos=glyphs.get(units[i]);if(pos&&atlas.complete)ctx.drawImage(atlas,pos[0],pos[1],12,12,x,y,12,12);else{ctx.strokeStyle='#b33';ctx.strokeRect(x,y,12,12)}}}
function filter(){const q=$('query').value.trim().toUpperCase();filtered=data.entries.filter(e=>!q||String(e.string_id)===q||tokens(e).map(t=>t.toString(16).toUpperCase().padStart(4,'0')).join(' ').includes(q));$('entry').replaceChildren();for(const e of filtered){const option=document.createElement('option');option.textContent=`${e.string_id} · ${e.status==='translated_pool_token_string'?'令牌串':'区外指针'}`;$('entry').append(option)}$('count').textContent=`${filtered.length} / ${data.entries.length} 个候选`;$('canvas').hidden=!filtered.length;$('info').textContent='';$('raw').value='';draw()}
$('query').addEventListener('input',filter);$('entry').onchange=draw;for(const [id,delta] of [['prev',-1],['next',1]])$(id).onclick=()=>{const next=$('entry').selectedIndex+delta;if(next>=0&&next<filtered.length){$('entry').selectedIndex=next;draw()}};atlas.onload=draw;atlas.src='glyph-atlas.png';filter();
</script></html>'''
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/text-pool.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('TEXT-POOL.md').read_text(encoding='utf-8')!=text:raise ValueError('stale text pool report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('TEXT-POOL.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('TEXT_POOL: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
