#!/usr/bin/env python3
"""Verify the original token formatter with native character names and tables."""
import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path
import struct
from PIL import Image,ImageDraw
try:
    from .catalog_people_ui import read,digest
    from .catalog_initial_characters import InitialCharacterProbe
    from .catalog_text_pool import native_call,token_units
    from .catalog_name_glyphs import render
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_initial_characters import InitialCharacterProbe
    from catalog_text_pool import native_call,token_units
    from catalog_name_glyphs import render

ARG_TYPES={7:(0,0x8038444),8:(1,0x8038454),12:(3,0x8038460),13:(2,0x803846C),15:(4,0x8038478)}
GETTERS={7:[0x803843C,0x8038440],8:[0x8038450],12:[0x803845C],13:[0x8038468],15:[0x8038474]}
VALUES=[-2147483648,-123,-1,0,1,9,10,42,999,123456,2147483647]
WIDTHS=[0,1,3,5,12]

def raw_tokens(tokens):return b''.join(struct.pack('<H',t) for t in tokens)+b'\0\0'
def sha(raw):return hashlib.sha256(raw).hexdigest()

def cases():
    result=[]
    def add(group,tokens,args,override=None):
        result.append(dict(id=f'formatter.{len(result):03d}',group=group,input_tokens=tokens,arguments=args,runtime_name_override=override))
    for value in VALUES:
        for width in WIDTHS:add('signed_integer_and_width',[0x132,7,0x13F],[dict(opcode=7,value=value,width=width)])
    for ident in range(33):add('initial_character_name',[0x132,8,0x13F],[dict(opcode=8,value=ident,width=0)])
    for token in (1,2,3,4,5,6,10,11,14,16,0x63,0x132):add('formatter_passthrough',[0x132,token,0x13F],[])
    for opcode in (12,13,15):
        for value in range(8):add('reference_name_table',[0x132,opcode,0x13F],[dict(opcode=opcode,value=value,width=0)])
    add('current_primary_name',[9],[])
    add('controlled_current_name_override',[9],[],[0x3B,0x132])
    add('controlled_current_name_override',[8],[dict(opcode=8,value=0,width=0)],[0x3B,0x132])
    add('mixed_argument_consumption',[9,7,8,9,12,13,15,7],[dict(opcode=o,value=v,width=w) for o,v,w in [(7,42,5),(8,2,0),(12,1,0),(13,1,0),(15,1,0),(7,-123,1)]])
    add('empty_string',[],[])
    return result

class FormatterProbe:
    def __init__(self,rom,known):
        from unicorn import UC_HOOK_CODE
        self.initial=InitialCharacterProbe(rom,known);self.p=self.initial.p;self.output=0x2040000;self.source=0x2042000;self.args=0x2044000;self.active=False
        self.reads=[];self.queries=[];p=self.p
        def hook(cpu,address,size,unused):
            if not self.active:return
            pointer=cpu.reg_read(p.regs[0])
            if address==0x8038588:
                ident=pointer&65535;offset=struct.unpack_from('<I',rom,0x57782C+ident*4)[0]-0x8000000
                self.queries.append(dict(string_id=ident,rom_offset=offset))
            elif self.args<=pointer<self.args+256:
                if (pointer-self.args)%8:raise ValueError('unaligned formatter argument read')
                self.reads.append(dict(function=address,argument_index=(pointer-self.args)//8))
        for address in {0x8038588}|{f for getters in GETTERS.values() for f in getters}:p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)

    def run(self,case):
        p=self.p;character=self.initial.manager+4;original=bytes(p.cpu.mem_read(character+0x128,0x20));override=case['runtime_name_override']
        if override is not None:p.cpu.mem_write(character+0x128,raw_tokens(override)+bytes(0x20-len(raw_tokens(override))))
        p.cpu.mem_write(self.output,b'\xA5'*4096);p.cpu.mem_write(self.source,raw_tokens(case['input_tokens']));p.cpu.mem_write(self.args,bytes(256))
        for i,a in enumerate(case['arguments']):
            kind,constructor=ARG_TYPES[a['opcode']];arguments=[self.args+i*8,a['value']&0xffffffff]
            if a['opcode']==7:arguments.append(a['width'])
            native_call(p,constructor,arguments)
        self.reads=[];self.queries=[];self.active=True
        try:length=native_call(p,0x8038680,[self.output,self.source,self.args,0])
        finally:self.active=False;p.cpu.mem_write(character+0x128,original)
        if length>512:raise ValueError('unexpected formatter output length')
        raw=bytes(p.cpu.mem_read(self.output,length*2+2))
        if raw[-2:]!=b'\0\0' or bytes(p.cpu.mem_read(self.output+len(raw),8))!=b'\xA5'*8:raise ValueError('formatter termination or guard mismatch')
        return dict(output_tokens=token_units(raw[:-2]),output_length=length,output_sha256=sha(raw),argument_reads=self.reads,queried_strings=self.queries,
            argument_records_hex=bytes(p.cpu.mem_read(self.args,len(case['arguments'])*8)).hex())

def expected(root,case,mappings,initial=None,pool=None):
    if initial is None:initial=read(root/'art/library/initial-characters.json')['entries']
    if pool is None:pool=read(root/'art/library/text-pool.json')['entries']
    out=[];reads=[];queries=[];index=0
    for token in case['input_tokens']:
        if token in ARG_TYPES:
            if index>=len(case['arguments']):raise ValueError('insufficient formatter arguments')
            a=case['arguments'][index]
            if a['opcode']!=token:raise ValueError('formatter argument order mismatch')
            reads.extend(dict(function=f,argument_index=index) for f in GETTERS[token]);index+=1
            if token==7:
                text=str(a['value']);digits=([0x22] if text.startswith('-') else [])+[0x11+int(ch) for ch in text.lstrip('-')]
                out.extend([0x10]*max(0,a['width']-len(digits))+digits)
            elif token==8:
                out.extend(case['runtime_name_override'] if a['value']==0 and case['runtime_name_override'] is not None else initial[a['value']]['name_token_units'])
            else:
                ref=mappings[token,a['value']];queries.append(ref);out.extend(token_units(bytes.fromhex(pool[ref['string_id']]['tokens_hex'])))
        elif token==9:out.extend(case['runtime_name_override'] if case['runtime_name_override'] is not None else initial[0]['name_token_units'])
        else:out.append(token)
    if index!=len(case['arguments']):raise ValueError('unused formatter arguments')
    return out,reads,queries

def pool_refs(root):
    pool=read(root/'art/library/text-pool.json');result=[]
    for token in (7,8,9,12,13,15):
        strings=[]
        for e in pool['entries']:
            if 'tokens_hex' not in e:continue
            positions=[i for i,v in enumerate(token_units(bytes.fromhex(e['tokens_hex']))) if v==token]
            if positions:strings.append(dict(string_id=e['string_id'],token_positions=positions))
        result.append(dict(token=token,occurrences=sum(len(s['token_positions']) for s in strings),strings=strings))
    return result

def build(root,rom,src):
    pool=read(root/'art/library/text-pool.json');initial=read(root/'art/library/initial-characters.json');classified=read(root/'art/library/original-classification.json')
    if sha(rom)!=pool['rom_sha256']:raise ValueError('ROM mismatch')
    probe=FormatterProbe(rom,{e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'});target=src/'text-formatter';target.mkdir(parents=True,exist_ok=True)
    entries=[];mappings=[]
    for c in cases():
        result=probe.run(c);path='text-formatter/'+c['id']+'.bin';(src/path).write_bytes(raw_tokens(result['output_tokens']))
        entries.append(dict(**c,**result,output_file=path))
        if c['group']=='reference_name_table':
            if len(result['queried_strings'])!=1:raise ValueError('expected one reference table query')
            mappings.append(dict(opcode=c['arguments'][0]['opcode'],value=c['arguments'][0]['value'],**result['queried_strings'][0]))
    return dict(schema_version=1,rom_sha256=pool['rom_sha256'],text_pool_sha256=digest(root/'art/library/text-pool.json'),initial_characters_sha256=digest(root/'art/library/initial-characters.json'),
        contract=dict(formatter=0x8038680,argument_stride=8,native_character_manager=True,native_argument_constructors=True,
            numeric_width_is_minimum=True,numeric_width_truncates=False,primary_name_source='native manager slot 0 current RAM name',
            reference_12='item name constructor/getter 0x080370C8/0x080374A4',reference_13='unidentified table family 0x08037774/0x080377D0',reference_15='unidentified table family 0x08037BE8/0x08037C3C',
            original_formatted_argument_count_parameter_verified=False,argument_type_validation_verified=False,
            gameplay_argument_values_verified=False,display_control_state_machine_verified=False,full_text_runtime_verified=False,
            controlled_boundaries='isolated original initial manager; supplied argument values; two explicit RAM-name override cases; rendering not executed'),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in [(0x38434,0x38480),(0x3860C,0x38834),(0x370C8,0x374C0),(0x37774,0x377EC),(0x37BE8,0x37C58)]],
        reference_name_mappings=mappings,pool_references=pool_refs(root),cases=entries,
        summary=dict(native_formatter_cases=len(entries),groups=dict(sorted(Counter(c['group'] for c in entries).items())),reference_name_mappings=len(mappings),
            native_argument_reads=sum(len(c['argument_reads']) for c in entries),native_string_queries=sum(len(c['queried_strings']) for c in entries),
            pool_placeholder_occurrences=sum(r['occurrences'] for r in pool_refs(root))))

def validate(root,data):
    pool=read(root/'art/library/text-pool.json');initial=read(root/'art/library/initial-characters.json')
    if data['schema_version']!=1 or data['rom_sha256']!=pool['rom_sha256'] or data['text_pool_sha256']!=digest(root/'art/library/text-pool.json') or data['initial_characters_sha256']!=digest(root/'art/library/initial-characters.json'):raise ValueError('stale formatter source')
    for key in ('original_formatted_argument_count_parameter_verified','argument_type_validation_verified','gameplay_argument_values_verified','display_control_state_machine_verified','full_text_runtime_verified'):
        if data['contract'][key]:raise ValueError('unsupported formatter scope')
    specs=cases()
    if len(data['cases'])!=len(specs):raise ValueError('formatter coverage mismatch')
    mappings={}
    for r in data['reference_name_mappings']:
        e=pool['entries'][r['string_id']]
        if e['status']!='translated_pool_token_string' or e['pointer_rom_offset']!=r['rom_offset']:raise ValueError('reference name source mismatch')
        mappings[r['opcode'],r['value']]={k:r[k] for k in ('string_id','rom_offset')}
    if set(mappings)!={(o,v) for o in (12,13,15) for v in range(8)}:raise ValueError('reference name coverage mismatch')
    for c,spec in zip(data['cases'],specs):
        if any(c[k]!=v for k,v in spec.items()):raise ValueError('formatter case input mismatch')
        tokens,reads,queries=expected(root,c,mappings,initial['entries'],pool['entries'])
        if c['output_tokens']!=tokens or c['output_length']!=len(tokens) or c['output_sha256']!=sha(raw_tokens(tokens)):raise ValueError('formatter output mismatch')
        if c['argument_reads']!=reads or c['queried_strings']!=queries:raise ValueError('formatter consumption/query mismatch')
        records=b''.join(bytes([ARG_TYPES[a['opcode']][0],a['width'],0,0])+struct.pack('<I',a['value']&0xffffffff) for a in c['arguments'])
        if c['argument_records_hex']!=records.hex():raise ValueError('native argument constructor mismatch')
    refs=pool_refs(root)
    if data['pool_references']!=refs:raise ValueError('formatter pool references mismatch')
    summary=dict(native_formatter_cases=len(specs),groups=dict(sorted(Counter(c['group'] for c in specs).items())),reference_name_mappings=len(mappings),native_argument_reads=sum(len(c['argument_reads']) for c in data['cases']),native_string_queries=sum(len(c['queried_strings']) for c in data['cases']),pool_placeholder_occurrences=sum(r['occurrences'] for r in refs))
    if data['summary']!=summary:raise ValueError('stale formatter summary')

def report(data):
    s=data['summary'];lines=['# 文本格式化占位符','',f"执行原函数 0x08038680，保存 {s['native_formatter_cases']} 个用例、{s['native_argument_reads']} 次参数字段读取和 {s['native_string_queries']} 次原字符串查询。",'',
        '## 已验证的格式化阶段', '',
        '| 令牌 | 参数消费 | 行为 |','|---:|---:|---|',
        '| 7 | 1 个八字节参数 | 有符号十进制整数；宽度不足左补 0x10，负号 0x22，数字 0x11–0x1A；不截断超过宽度的数值，覆盖 INT32 两端。 |',
        '| 8 | 1 | 真实初始化管理器中编号 0–32 的当前姓名；本批只验证这些编号。 |',
        '| 9 | 0 | 从真实管理器取得编号 0 的当前 RAM 姓名，两个受控改名用例验证了动态读取。 |',
        '| 12 | 1 | 经原物品构造器与名称 getter 查询字符串。 |',
        '| 13 | 1 | 经 0x08037774/0x080377D0 查询名称，类别语义未确认。 |',
        '| 15 | 1 | 经 0x08037BE8/0x08037C3C 查询名称，类别语义未确认。 |', '',
        '其他已测单元在本阶段原样保留，包括 1–6、10、11、14。空串以 0 终止。混合用例验证参数顺序：令牌 9 不移动参数位置，7/8/12/13/15 各消费一项。参数记录由原构造代码产生；没有宣称原函数会校验类型标签或参数数量。', '',
        '## 原文本池中的位置', '', '| 令牌 | 出现次数 | 涉及字符串数 |','|---:|---:|---:|']
    lines += [f"| {r['token']} | {r['occurrences']} | {len(r['strings'])} |" for r in data['pool_references']]
    lines += ['', '## 范围', '',
        '格式化阶段与显示阶段分开。这里没有执行等待输入、换行、翻页、音效或窗口状态机，也没有证明测试参数是剧情运行时取值。名称表每类只测 0–7，不能当作完整物品或其他类别目录。输出预览用原字形及诊断灰度色板；保留的低值单元显示为红框，不执行它们。', '',
        '原输入、参数、输出、字段读取、名称查询和文本池位置见 [text-formatter.json](text-formatter.json)。完整整理包 text-formatter/index.html 可逐项核对原输出图片与二进制数据。','']
    return '\n'.join(lines)

def preview(root,src,data):
    target=src/'text-formatter';glyphs={g['token']:bytes.fromhex(g['raw_hex']) for g in read(root/'art/library/text-pool.json')['glyphs']};rows=[]
    for c in data['cases']:
        tokens=c['output_tokens'];image=Image.new('RGBA',(max(1,len(tokens))*12,12));draw=ImageDraw.Draw(image)
        for i,t in enumerate(tokens):
            if t in glyphs:image.paste(render(glyphs[t]),(i*12,0))
            else:draw.rectangle((i*12,0,i*12+11,11),outline=(190,40,40,255))
        name=c['id']+'.png';image.save(target/name)
        rows.append(f'<section><h2>{c["id"]} · {c["group"]}</h2><img style="height:36px" src="{name}"><p><a href="{Path(c["output_file"]).name}">输出二进制</a></p><details><summary>输入、输出与原字段读取</summary><pre>{html.escape(json.dumps(c,ensure_ascii=False,indent=2))}</pre></details></section>')
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>文本格式化原输出</title><style>body{font:16px sans-serif;background:#eee;padding:24px}img{image-rendering:pixelated;max-width:100%}section{border-bottom:1px solid #aaa;padding:15px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>文本格式化原输出</h1><p><a href="../index.html">返回素材库</a> · <a href="../TEXT-FORMATTER.md">验证范围</a> · <a href="../text-pool/index.html">原文本池</a></p><p>控制输入下执行原格式化代码，参数不代表实战取值。红框是本阶段保留的低值单元，未执行显示控制。色板为诊断灰度。</p>'+''.join(rows)+'</html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/text-formatter.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('TEXT-FORMATTER.md').read_text(encoding='utf-8')!=text:raise ValueError('stale formatter report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('TEXT-FORMATTER.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('TEXT_FORMATTER: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
