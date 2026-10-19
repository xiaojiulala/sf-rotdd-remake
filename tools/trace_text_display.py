#!/usr/bin/env python3
"""Record native display-token dispatch, field stores and row-limit behavior."""
import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path
import struct
try:
    from .catalog_people_ui import read,digest
    from .catalog_text_pool import native_call,token_units
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from catalog_text_pool import native_call,token_units
    from investigate_original_gaps import LoaderProbe

TOKENS=list(range(17))+[0x63,0x132]
PROFILES=[dict(index=0,column=5,counter22=0x1234,counter26=0x2345,flag24=0,flag31=0,flag32=0,flag33=0),
          dict(index=1,column=9,counter22=0x3456,counter26=0x4567,flag24=0x55,flag31=1,flag32=1,flag33=0),
          dict(index=1,column=250,counter22=0x5678,counter26=0x6789,flag24=0x55,flag31=0,flag32=1,flag33=1),
          dict(index=2,column=0,counter22=0xFFFF,counter26=0xFFFF,flag24=0x55,flag31=1,flag32=1,flag33=3)]
STATES={0:7,1:13,2:21,3:15,4:23,5:17,14:25}

def sha(raw):return hashlib.sha256(raw).hexdigest()

def specs():
    return [dict(id=f'display.{i:03d}',token=t,mode=m,row=r,profile=p) for i,(t,m,r,p) in enumerate((t,m,r,p) for t in TOKENS for m in (0,1) for r in (0,1,2,3,255) for p in range(len(PROFILES)))]

def initial_bytes(spec):
    p=PROFILES[spec['profile']];raw=bytearray(128)
    struct.pack_into('<I',raw,0x14,0x2051000);struct.pack_into('<H',raw,0x1E,p['index']);raw[0x20]=p['column'];raw[0x21]=spec['row']
    struct.pack_into('<H',raw,0x22,p['counter22']);struct.pack_into('<H',raw,0x26,p['counter26']);raw[0x24]=p['flag24'];raw[0x29]=spec['mode']
    for key,off in [('flag31',0x31),('flag32',0x32),('flag33',0x33)]:raw[off]=p[key]
    struct.pack_into('<I',raw,0x38,6);return bytes(raw)

def expected(spec):
    raw=bytearray(initial_bytes(spec));t=spec['token'];p=PROFILES[spec['profile']]
    if t in STATES:struct.pack_into('<I',raw,0x38,STATES[t])
    if t in (1,14):raw[0x24]=1;struct.pack_into('<H',raw,0x26,0)
    if t in (2,4):struct.pack_into('<H',raw,0x22,0)
    if t in (1,2,3,4,5,10,14):struct.pack_into('<H',raw,0x1E,p['index']+1)
    if t==10:raw[0x21]=(raw[0x21]+1)&255;raw[0x20]=0
    if t!=0:
        limit=1 if spec['mode'] else 2
        if raw[0x21]>limit:raw[0x21]=limit;raw[0x20]=0;struct.pack_into('<I',raw,0x38,27)
    if t not in STATES and t!=10:raw[0x31]=int(t==0x63 or (p['flag32']!=0 and p['index']<=p['flag33']))
    events=[dict(interface_slot=0xF8,args=[0x25C,0xE9,0],stack_arg=0)] if t in (1,14) else []
    return bytes(raw),events

def state_fields(raw):
    return dict(state=struct.unpack_from('<I',raw,0x38)[0],index=struct.unpack_from('<H',raw,0x1E)[0],column=raw[0x20],row=raw[0x21],
        counter22=struct.unpack_from('<H',raw,0x22)[0],counter26=struct.unpack_from('<H',raw,0x26)[0],flag24=raw[0x24],flag31=raw[0x31])

class DisplayProbe:
    def __init__(self,rom):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.p=p=LoaderProbe(rom);self.obj=0x2050000;self.source=0x2051000;self.service=0x2060000;self.vtable=0x2061000;self.callee=0x2062000
        self.active=False;self.events=[];self.writes=[]
        p.cpu.mem_write(self.service,struct.pack('<I',self.vtable));p.cpu.mem_write(self.vtable+0xF8,struct.pack('<I',self.callee|1))
        self.optional_service_global=struct.unpack_from('<I',rom,0x3D0B4)[0]
        if bytes(p.cpu.mem_read(self.optional_service_global,4))!=bytes(4):raise ValueError('unexpected optional service state')
        def code(cpu,address,size,unused):
            if address==0x805D008:cpu.reg_write(p.regs[0],self.service)
            else:
                self.events.append(dict(interface_slot=0xF8,args=[cpu.reg_read(r) for r in p.regs[1:]],stack_arg=int.from_bytes(cpu.mem_read(cpu.reg_read(p.sp),4),'little')))
                cpu.reg_write(p.regs[0],0)
            cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        def write(cpu,access,address,size,value,unused):
            if self.active:self.writes.append(dict(offset=address-self.obj,size=size,value=value,rom_pc=cpu.reg_read(p.pc)-0x8000000))
        for address in (0x805D008,self.callee):p.cpu.hook_add(UC_HOOK_CODE,code,begin=address,end=address)
        p.cpu.hook_add(UC_HOOK_MEM_WRITE,write,begin=self.obj,end=self.obj+127)

    def run(self,spec):
        p=self.p;p.cpu.mem_write(self.obj,initial_bytes(spec)+b'\xA5'*8);p.cpu.mem_write(self.source,struct.pack('<'+'H'*(PROFILES[spec['profile']]['index']+2),*([0x132]*PROFILES[spec['profile']]['index']+[spec['token'],0])))
        self.events=[];self.writes=[];self.active=True
        try:native_call(p,0x8044418,[self.obj])
        finally:self.active=False
        after=bytes(p.cpu.mem_read(self.obj,128))
        if bytes(p.cpu.mem_read(self.obj+128,8))!=b'\xA5'*8:raise ValueError('display object guard changed')
        if bytes(p.cpu.mem_read(self.optional_service_global,4))!=bytes(4):raise ValueError('display changed absent optional service')
        return after,self.events,self.writes

def references(root):
    pool=read(root/'art/library/text-pool.json');refs=[]
    for token in (0,1,2,3,4,5,10,14):
        rows=[]
        for e in pool['entries']:
            if 'tokens_hex' not in e:continue
            units=token_units(bytes.fromhex(e['tokens_hex']))+[0];positions=[i for i,v in enumerate(units) if v==token]
            if positions:rows.append(dict(string_id=e['string_id'],token_positions=positions))
        refs.append(dict(token=token,occurrences=sum(len(r['token_positions']) for r in rows),strings=rows))
    return refs

def build(root,rom,src):
    pool=read(root/'art/library/text-pool.json')
    if sha(rom)!=pool['rom_sha256']:raise ValueError('ROM mismatch')
    probe=DisplayProbe(rom);target=src/'text-display';target.mkdir(parents=True,exist_ok=True);entries=[];traces=[];by_trace={};snapshots=bytearray()
    for spec in specs():
        after,events,writes=probe.run(spec);wanted,expected_events=expected(spec)
        if after!=wanted or events!=expected_events:raise ValueError(f'display result mismatch {spec}: {state_fields(after)} vs {state_fields(wanted)}')
        key=json.dumps(writes,sort_keys=True)
        if key not in by_trace:
            ident=f'display.write.{len(traces):03d}';by_trace[key]=ident;traces.append(dict(id=ident,writes=writes))
        before=initial_bytes(spec);offset=len(snapshots);snapshots.extend(before+after)
        entries.append(dict(**spec,before_hex=before.hex(),after_hex=after.hex(),fields=state_fields(after),ui_requests=events,write_trace_id=by_trace[key],snapshot_offset=offset))
    presence=[]
    for pointer in (0,1,0x2000000,0x81F0000,0xFFFFFFFF):
        probe.p.cpu.mem_write(probe.optional_service_global,struct.pack('<I',pointer))
        value=native_call(probe.p,0x803D0A4,[])
        if value!=int(pointer!=0):raise ValueError('optional service presence predicate mismatch')
        presence.append(dict(pointer=pointer,native_return=value))
    probe.p.cpu.mem_write(probe.optional_service_global,bytes(4))
    raw=bytes(snapshots);(target/'objects-before-after.bin').write_bytes(raw)
    return dict(schema_version=1,rom_sha256=pool['rom_sha256'],text_pool_sha256=digest(root/'art/library/text-pool.json'),
        contract=dict(dispatch_function=0x8044418,row_limit_function=0x8045440,initial_state=6,initial_profiles=PROFILES,object_size=128,
            isolated_ui_getter=0x805D008,isolated_ui_interface_slot=0xF8,optional_service_absent=True,optional_service_check=0x803D0A4,optional_service_global=0x3000300,optional_service_role_verified=False,
            controlled_initial_object=True,full_state_machine_verified=False,wait_input_semantics_verified=False,
            actual_window_layout_verified=False,gameplay_reachability_verified=False,ui_request_effect_executed=False,
            ordinary_character_advance_executed=False,scope='one dispatch invocation and native row-limit helper; UI request service captured, unnamed optional service pointer zero'),
        code_sha256=[dict(start=a,end=b,sha256=sha(rom[a:b])) for a,b in [(0x44418,0x44588),(0x45440,0x4548C),(0x451B0,0x4523C),(0x3D0A4,0x3D0C0)]],
        snapshots=dict(file='text-display/objects-before-after.bin',size=len(raw),sha256=sha(raw),record_stride=256),
        optional_service_presence_cases=presence,
        pool_references=references(root),write_traces=traces,cases=entries,
        summary=dict(native_dispatch_cases=len(entries),unique_write_traces=len(traces),ui_requests=sum(len(e['ui_requests']) for e in entries),
            final_states=dict(sorted(Counter(str(e['fields']['state']) for e in entries).items())),profiles=len(PROFILES),tested_tokens=len(TOKENS)))

def validate(root,data):
    pool=read(root/'art/library/text-pool.json');c=data['contract']
    if data['schema_version']!=1 or data['rom_sha256']!=pool['rom_sha256'] or data['text_pool_sha256']!=digest(root/'art/library/text-pool.json'):raise ValueError('stale display source')
    if c['initial_profiles']!=PROFILES or c['dispatch_function']!=0x8044418 or c['row_limit_function']!=0x8045440:raise ValueError('unsupported display probe contract')
    for key in ('full_state_machine_verified','wait_input_semantics_verified','actual_window_layout_verified','gameplay_reachability_verified','ui_request_effect_executed','ordinary_character_advance_executed'):
        if c[key]:raise ValueError('unsupported display scope')
    if 'audio_service_absent' in c or not c.get('optional_service_absent') or c.get('optional_service_check')!=0x803D0A4 or c.get('optional_service_global')!=0x3000300 or c.get('optional_service_role_verified') is not False:
        raise ValueError('unsupported optional service identity or audio label')
    if data.get('optional_service_presence_cases')!=[dict(pointer=p,native_return=int(p!=0)) for p in (0,1,0x2000000,0x81F0000,0xFFFFFFFF)]:raise ValueError('optional service predicate coverage mismatch')
    traces={t['id']:t['writes'] for t in data['write_traces']}
    if len(traces)!=len(data['write_traces']) or [t['id'] for t in data['write_traces']]!=[f'display.write.{i:03d}' for i in range(len(traces))]:raise ValueError('duplicate or invalid display traces')
    if len(data['cases'])!=len(specs()):raise ValueError('display coverage mismatch')
    snapshots=bytearray();used=set()
    for e,spec in zip(data['cases'],specs()):
        if any(e[k]!=v for k,v in spec.items()):raise ValueError('display input mismatch')
        before=initial_bytes(spec);after,events=expected(spec)
        if e['before_hex']!=before.hex() or e['after_hex']!=after.hex() or e['fields']!=state_fields(after) or e['ui_requests']!=events:raise ValueError('display result mismatch')
        if e['snapshot_offset']!=len(snapshots):raise ValueError('display snapshot offset mismatch')
        snapshots.extend(before+after);raw=bytearray(before);used.add(e['write_trace_id'])
        for w in traces[e['write_trace_id']]:
            if w['size'] not in (1,2,4) or not 0<=w['offset']<=128-w['size'] or not (0x44418<=w['rom_pc']<0x44588 or 0x45440<=w['rom_pc']<0x4548C):raise ValueError('invalid native display write')
            raw[w['offset']:w['offset']+w['size']]=w['value'].to_bytes(w['size'],'little')
        if bytes(raw)!=after:raise ValueError('display write trace does not reproduce result')
    if used!=set(traces):raise ValueError('unused display write trace')
    if data['snapshots']!=dict(file='text-display/objects-before-after.bin',size=len(snapshots),sha256=sha(snapshots),record_stride=256):raise ValueError('display snapshot mismatch')
    if data['pool_references']!=references(root):raise ValueError('display pool references mismatch')
    summary=dict(native_dispatch_cases=len(data['cases']),unique_write_traces=len(traces),ui_requests=sum(len(e['ui_requests']) for e in data['cases']),final_states=dict(sorted(Counter(str(e['fields']['state']) for e in data['cases']).items())),profiles=len(PROFILES),tested_tokens=len(TOKENS))
    if data['summary']!=summary:raise ValueError('stale display summary')

def report(data):
    s=data['summary'];lines=['# 文本显示令牌与行限','',f"执行原显示分发函数 0x08044418，共 {s['native_dispatch_cases']} 例，覆盖 19 个单元值、两种模式、五个初始行号与四组位置/计数/标志。保存 {s['unique_write_traces']} 类原写入轨迹及 {s['ui_requests']} 次隔离 UI 请求。",'',
        '原文本对象 +0x14 为串指针，+0x1E 为位置，+0x20/+0x21 为列/行，+0x29 为模式，+0x38 为状态。本批统一从状态 6 开始，执行一次分发，不推定完整显示状态机。', '',
        '| 令牌 | 行限前分支 | 位置推进 | 已确认附加写入 |','|---:|---|---:|---|',
        '| 0 | 状态 7 | 0 | 不走本批行限处理 |','| 1 | 状态 13 | 1 | +0x24=1，+0x26 清零；发 UI 请求 |','| 2 | 状态 21 | 1 | +0x22 清零 |','| 3 | 状态 15 | 1 | 本阶段保留其他已测计数 |','| 4 | 状态 23 | 1 | +0x22 清零 |','| 5 | 状态 17 | 1 | 本阶段保留其他已测计数 |','| 10 | 行+1、列=0 | 1 | 随后执行原行限函数 |','| 14 | 状态 25 | 1 | +0x24=1，+0x26 清零；发 UI 请求 |', '',
        'UI 请求使用原虚调用路径，但外部服务被隔离，捕获的参数为接口 +0xF8、0x25C/0xE9/0/栈参数 0。没有把这些状态直接命名为“按键等待”或“翻页”，因为后续状态处理和请求效果尚未执行。未命名可选服务的 0x03000300 指针保持零；原 0x0803D0A4 只判断该字是否非零。另以 0/1/RAM/ROM/FFFFFFFF 五种值执行原谓词，未解引用或验证目标对象。此前“音频服务”名称缺乏证据，已撤回；相关 0x0803D1AC 入口包含头像选择器调用，这是静态线索，整体服务用途仍待确认。', '',
        '## 行限及普通字符路径', '',
        '原 0x08045440：模式 0 将超限行归到 2，模式 1 归到 1，同时列归零、状态设为 27。多条令牌路径都会调用它，所以最终状态可能覆盖上表的初始分支。行号按字节写入，初始 255 遇到令牌 10 会先回绕到 0；这不代表该行号在实战中可达。', '',
        '其他已测值走普通字符分支，该函数本身不推进位置。0x63 会设置 +0x31；其他普通值还取决于 +0x32 标志和 +0x33 位置边界。字符实际绘制与之后的位置推进未在本批执行。', '',
        '## 保存与后续', '',
        '输入对象、输出对象、写入宽度/值/原 PC 和文本池位置见 [text-display.json](text-display.json)。完整包 text-display/index.html 可逐项查看。二进制对象快照包含固定测试地址，只用于证据核对，不直接用于移植游戏内存。', '',
        '继续查状态 7、13、15、17、21、23、25、27 的后续处理、真实窗口布局和按钮确认；职业/类型描述独立整理。','']
    return '\n'.join(lines)

def preview(src,data):
    rows=''.join(f'<tr><td>{e["id"]}</td><td>{e["token"]:04X}</td><td>{e["mode"]}/{e["row"]}/{e["profile"]}</td><td>{e["fields"]["state"]}</td><td>{e["fields"]["row"]}/{e["fields"]["column"]}/{e["fields"]["index"]}</td><td><details><summary>原数据与写入引用</summary><pre>{html.escape(json.dumps(e,ensure_ascii=False,indent=2))}</pre></details></td></tr>' for e in data['cases'])
    page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>文本显示分发核对</title><style>body{font:16px sans-serif;padding:24px;background:#eee}td{padding:8px;border-bottom:1px solid #bbb}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>文本显示分发核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../TEXT-DISPLAY.md">证据与范围</a> · <a href="../text-formatter/index.html">格式化阶段</a> · <a href="objects-before-after.bin">全部对象前后快照</a></p><p>控制输入下执行一次分发与原行限函数。UI 请求效果、后续显示状态及按钮行为未执行；固定测试地址不用于游戏导入。</p><table><tr><th>用例</th><th>令牌</th><th>模式/初始行/配置</th><th>最终状态</th><th>最终行/列/位置</th><th>证据</th></tr>'+rows+'</table></html>'
    target=src/'text-display';(target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/text-display.json';data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('TEXT-DISPLAY.md').read_text(encoding='utf-8')!=text:raise ValueError('stale display report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('TEXT-DISPLAY.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('TEXT_DISPLAY: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
