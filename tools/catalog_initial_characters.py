#!/usr/bin/env python3
"""Reconstruct ROM-backed initial character slots, encoded names and graphics."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
try:
    from .catalog_people_ui import read,digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from catalog_people_ui import read,digest
    from investigate_original_gaps import LoaderProbe

INIT_BASE=0x1EF9F8
NAME_BASE=0xFBD


def read_tokens(rom,offset):
    values=[]
    for i in range(64):
        if not 0<=offset+i*2<=len(rom)-2:raise ValueError('name outside ROM')
        value=struct.unpack_from('<H',rom,offset+i*2)[0]
        if value==0:return values
        values.append(value)
    raise ValueError('unterminated name')


class InitialCharacterProbe:
    def __init__(self,rom,known):
        from unicorn import UC_HOOK_CODE
        self.p=p=LoaderProbe(rom);self.cursor=0x2200000;self.captures=[]
        self.manager=0x2004000;self.entity=0x2010000;self.selector_obj=0x2019000;self.context=0x2030070
        def hook(cpu,address,size,unused):
            if address==0x8000440:
                length=cpu.reg_read(p.regs[0]);pointer=self.cursor;self.cursor+=(length+31)//32*32
                if not 0<length<=0x1000:raise ValueError('unexpected graphic allocation')
                cpu.mem_write(pointer,bytes(length));cpu.reg_write(p.regs[0],pointer)
            elif address==0x801829C:pass
            elif address==0x801868C:
                offset=cpu.reg_read(p.regs[1])-0x8000000
                if offset not in known:raise ValueError('unknown initial graphic')
                self.captures.append(known[offset]['id']);cpu.reg_write(p.pc,0x3000000);return
            elif address==0x2020000:cpu.reg_write(p.regs[0],self.entity)
            else:cpu.reg_write(p.regs[0],0)
            cpu.reg_write(p.pc,cpu.reg_read(p.lr))
        for address in (0x8000440,0x801829C,0x801868C,0x2020000,0x8028518,0x802853C,0x802F658,0x802F6B8):
            p.cpu.hook_add(UC_HOOK_CODE,hook,begin=address,end=address)
        self.call(0x8028B64,[self.manager],limit=8_000_000)
        # Register the real initialized manager with the original singleton getter.
        p.cpu.mem_write(struct.unpack_from('<I',rom,0x28B1C)[0],struct.pack('<I',self.manager))
        # The original class/status query implementations need only this service vtable.
        p.cpu.mem_write(struct.unpack_from('<I',rom,0x35784)[0],struct.pack('<I',0x2018000))
        p.cpu.mem_write(0x2018000,rom[0x3582C:0x35830])
        # Node-to-entity relationship is bridged; character interfaces stay native.
        p.cpu.mem_write(0x201B008,struct.pack('<I',0x201D000));p.cpu.mem_write(0x201D014,struct.pack('<I',0x2020001))

    def call(self,address,args=(),stack=(),limit=200000):
        p=self.p
        for reg,value in zip(p.regs,list(args)+[0]*4):p.cpu.reg_write(reg,value)
        p.cpu.reg_write(p.sp,0x3007000);p.cpu.reg_write(p.lr,0x3000001)
        for i,value in enumerate(stack):p.cpu.mem_write(0x3007000+i*4,struct.pack('<I',value))
        p.cpu.emu_start(address|1,0x3000000,count=limit)
        if p.cpu.reg_read(p.pc)!=0x3000000:raise ValueError(f'initial character call did not finish: {address:08X}')
        return p.cpu.reg_read(p.regs[0])

    def select(self,address,ident):
        p=self.p;p.cpu.mem_write(self.selector_obj,bytes(0x200));p.cpu.mem_write(self.selector_obj+0xBC,b'\xff'*4)
        self.captures=[];self.call(address,[self.selector_obj,ident])
        if len(self.captures)!=1:raise ValueError('expected one initial graphic')
        return self.captures[0]

    def inspect(self,ident):
        p=self.p;character=self.call(0x8028C80,[self.manager,ident])
        if character!=self.manager+4+ident*0x158:raise ValueError('unexpected character slot')
        initial=bytes(p.cpu.mem_read(character,0x158))
        self.call(0x802819C,[self.entity]);self.call(0x80281CC,[self.entity,ident])
        if struct.unpack('<I',p.cpu.mem_read(self.entity+0x18,4))[0]!=character:raise ValueError('native entity did not bind to character')
        p.cpu.mem_write(self.context-0x70,bytes(0x1000))
        self.call(0x8071198,[self.context]);record_ptr=self.context+12
        self.call(0x80301E0,[0x201C000,record_ptr,0x201B000])
        record=bytes(p.cpu.mem_read(record_ptr,72))
        p.cpu.mem_write(0x201E000,struct.pack('<I',ident));ptr=self.call(0x80368EC,[0x201E000])
        query_class=self.call(0x8035BCC,[0x2018000,ident]);query_variant=self.call(0x8035BA8,[0x2018000,ident])
        map_id=self.select(0x8003E40,ident);portrait_id=self.select(0x8019AD4,ident)
        # This is the constructor/default record state, before normal action-specific edits.
        battle_obj=self.context-0x70
        native_state=self.call(0x8065A68,[battle_obj,struct.unpack_from('<I',record,0x18)[0]])
        repaired=native_state==0xFFFFFFFF
        if repaired:
            from unicorn.arm_const import UC_ARM_REG_R4,UC_ARM_REG_R7
            # Execute the original fallback block, including its call to the
            # record accessor, instead of inventing an action-state input.
            p.cpu.reg_write(UC_ARM_REG_R4,self.context);p.cpu.reg_write(UC_ARM_REG_R7,battle_obj)
            p.cpu.emu_start(0x8062A2D,0x8062A4A,count=3000)
            if p.cpu.reg_read(p.pc)!=0x8062A4A:raise ValueError('native fallback did not finish')
            native_state=struct.unpack('<I',p.cpu.mem_read(battle_obj+0xCF0,4))[0]
        p.cpu.mem_write(battle_obj+0xCF0,struct.pack('<I',native_state));self.captures=[]
        presentation=bytes(p.cpu.mem_read(record_ptr,72))
        try:
            self.call(0x8065464,[battle_obj,struct.unpack_from('<I',record,4)[0],struct.unpack_from('<I',record)[0],record[0x31]],
                [struct.unpack_from('<I',record,0x3C)[0],struct.unpack_from('<I',record,0x38)[0]])
        except Exception as error:raise ValueError(f'body slot {ident}, PC {p.cpu.reg_read(p.pc):08X}') from error
        if len(self.captures)!=1:raise ValueError('expected one initial battle body')
        return initial,record,dict(name_pointer=ptr,manager_slot_offset=character-self.manager,
            native_fallback_executed=repaired,presentation_record_hex=presentation.hex(),
            native_class_query=query_class,native_variant_query=query_variant,native_battle_state=native_state,
            map_resource_id=map_id,portrait_resource_id=portrait_id,battle_resource_id=self.captures[0])


def build(root,rom,src):
    classified=read(root/'art/library/original-classification.json');writer=read(root/'art/library/regular-record-writer.json')
    if hashlib.sha256(rom).hexdigest()!=classified['rom_sha256']:raise ValueError('ROM mismatch')
    known={e['rom_offset']:e for e in classified['entries'] if e['kind']=='sprite'}
    probe=InitialCharacterProbe(rom,known);target=src/'initial-characters';target.mkdir(parents=True,exist_ok=True)
    entries=[]
    for ident in range(33):
        actor,record,selected=probe.inspect(ident);pointer=selected.pop('name_pointer');name_offset=pointer-0x8000000
        tokens=read_tokens(rom,name_offset);name_raw=b''.join(struct.pack('<H',v) for v in tokens)+b'\x00\x00'
        if actor[0x128:0x128+len(name_raw)]!=name_raw:raise ValueError('constructor name differs from native name lookup')
        paths={}
        for label,raw in [('character',actor),('battle-record',record),('presentation-record',bytes.fromhex(selected['presentation_record_hex']))]:
            name=f'initial-characters/slot-{ident:02d}-{label}.bin';(src/name).write_bytes(raw)
            paths[label]=dict(file=name,size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        entries.append(dict(id=f'initial.character.{ident:02d}',slot_id=ident,initialization_table_rom_offset=INIT_BASE+ident*20,
            initialization_table_raw_hex=rom[INIT_BASE+ident*20:INIT_BASE+(ident+1)*20].hex(),
            name_string_id=NAME_BASE+ident,name_rom_offset=name_offset,name_token_units=tokens,unicode_name=None,
            name_encoding='original_u16_glyph_tokens_not_unicode',snapshots=paths,
            record_fields={f['name']:int.from_bytes(record[f['offset']:f['offset']+f['size']],'little') for f in writer['layout']['fields']},**selected))
    return dict(schema_version=1,rom_sha256=classified['rom_sha256'],classification_sha256=digest(root/'art/library/original-classification.json'),
        writer_schema_sha256=digest(root/'art/library/regular-record-writer.json'),
        native_code_sha256=[dict(start=a,end=b,sha256=hashlib.sha256(rom[a:b]).hexdigest()) for a,b in
            [(0x28B64,0x28BEC),(0x2819C,0x281FC),(0x2A110,0x2A31C),(0x368D0,0x36934),(0x35BA8,0x35C00),(0x62A2C,0x62A4A)]],
        contract=dict(initial_manager_constructor=0x8028B64,slot_lookup=0x8028C80,entity_binding=0x80281CC,
            initialization_row_stride=20,character_stride=0x158,name_base_string_id=NAME_BASE,
            native_character_interfaces=True,native_status_and_equipment=True,native_name_lookup=True,
            controlled_boundaries=['node/entity bridge','neutral map coordinate and terrain lookups','sprite allocation/init/upload'],
            service_shell='original service vtable with native class/status getters; other service state zeroed',
            battle_object_zeroed_per_slot=True,native_default_state_fallback=0x8062A2C,
            unicode_name_decoding_verified=False,font_mapping_verified=False,party_membership_verified=False,
            runtime_save_state_loaded=False,full_regular_battle_pipeline_verified=False,all_variants_covered=False,
            graphic_scope='initial slot/native selector results; battle uses constructor/default record before action-specific edits'),
        summary=dict(initial_slots=len(entries),encoded_name_entries=len(entries),unicode_names_decoded=0,
            distinct_map_resources=len({e['map_resource_id'] for e in entries}),distinct_portrait_resources=len({e['portrait_resource_id'] for e in entries}),
            distinct_battle_resources=len({e['battle_resource_id'] for e in entries}),
            native_fallback_cases=sum(e['native_fallback_executed'] for e in entries)),entries=entries)


def validate(root,data):
    classified=read(root/'art/library/original-classification.json');writer=read(root/'art/library/regular-record-writer.json')
    if data['schema_version']!=1 or data['rom_sha256']!=classified['rom_sha256']:raise ValueError('ROM/schema mismatch')
    if data['classification_sha256']!=digest(root/'art/library/original-classification.json') or data['writer_schema_sha256']!=digest(root/'art/library/regular-record-writer.json'):raise ValueError('stale initial character source')
    known={e['id']:e for e in classified['entries'] if e['kind']=='sprite'}
    if [e['slot_id'] for e in data['entries']]!=list(range(33)):raise ValueError('initial slot coverage mismatch')
    for e in data['entries']:
        i=e['slot_id']
        if e['manager_slot_offset']!=4+i*0x158 or e['initialization_table_rom_offset']!=INIT_BASE+i*20 or e['name_string_id']!=NAME_BASE+i:raise ValueError('initial slot source mismatch')
        raw=bytes.fromhex(e['initialization_table_raw_hex'])
        if len(raw)!=20 or raw[0]!=i:raise ValueError('invalid ROM initialization row')
        if e['unicode_name'] is not None or e['name_encoding']!='original_u16_glyph_tokens_not_unicode':raise ValueError('unproven name decoding')
        if not e['name_token_units'] or any(not 0<v<=65535 for v in e['name_token_units']):raise ValueError('invalid name tokens')
        if e['record_fields']['interface_id']!=i or e['record_fields']['graphic_id']!=i:raise ValueError('initial identity/graphic mismatch')
        for key in ('map_resource_id','portrait_resource_id','battle_resource_id'):
            if e[key] not in known:raise ValueError('unknown initial graphic')
        if known[e['map_resource_id']]['category']!='map_actor' or known[e['portrait_resource_id']]['category']!='portrait' or known[e['battle_resource_id']]['category']!='battle_actor':raise ValueError('unexpected initial graphic category')
        if e['snapshots']['character']['size']!=0x158 or e['snapshots']['battle-record']['size']!=72:raise ValueError('invalid snapshot sizes')
        presentation=bytes.fromhex(e['presentation_record_hex'])
        if len(presentation)!=72 or e['snapshots']['presentation-record']['size']!=72:raise ValueError('invalid presentation snapshot')
        if e['native_fallback_executed'] and (struct.unpack_from('<I',presentation,0x18)[0]!=1 or e['native_battle_state']!=1):raise ValueError('invalid native state fallback')
    for field in ('unicode_name_decoding_verified','font_mapping_verified','party_membership_verified','runtime_save_state_loaded','full_regular_battle_pipeline_verified','all_variants_covered'):
        if data['contract'][field]:raise ValueError('unsupported initial character scope')
    expected=dict(initial_slots=33,encoded_name_entries=33,unicode_names_decoded=0,
        distinct_map_resources=len({e['map_resource_id'] for e in data['entries']}),distinct_portrait_resources=len({e['portrait_resource_id'] for e in data['entries']}),
        distinct_battle_resources=len({e['battle_resource_id'] for e in data['entries']}),
        native_fallback_cases=sum(e['native_fallback_executed'] for e in data['entries']))
    if data['summary']!=expected:raise ValueError('stale initial character summary')


def report(data):
    s=data['summary'];lines=['# ROM 初始化角色与名称编码','',
        f"执行原角色管理器构造代码，获得 {s['initial_slots']} 个初始化槽。名称、属性、装备、状态与角色接口从 ROM 初始化流程取得，不再使用标记数值替身。",'',
        '## 已确认来源','',
        '- 0x08028B64 构造管理器，循环初始化编号 0–32；0x08028C80 按 0x158 字节步长取得角色。初始化主表位于 ROM 0x001EF9F8，每行 20 字节。',
        '- 原实体绑定 0x080281CC 将实体连接到管理器角色；常规写入函数 0x080301E0 读取其真实接口。在这批初始化槽中身份编号与图形编号相等，这不能推广为所有运行状态的不变量。',
        '- 名称查询 0x080368EC 使用字符串号 0x0FBD + 编号，0x08038588 返回原 16 位字符串；原初始化代码将它复制到角色 +0x128，已逐字节核对。',
        '- 地图与头像选择器使用同一管理器的原类型/状态查询，记录实际选中图形；战斗选择器使用初始常规记录及原条件计算。未推定成长、转职或战斗中途的全部变体。', '',
        '默认记录的动作状态经原计算返回无效时，实际执行 0x08062A2C–0x08062A4A 的原回退片段，将状态字段改为 1。写入记录与回退后的呈现记录分别保存，不通过手填状态跳过此步骤。', '',
        '## 名称编码与图形','',
        '名称是游戏内部字形令牌，不是 Unicode。以下十六进制值保持原样，待定位字库与编码映射后再确认汉字或日文姓名。不能直接按 UTF-16 解码。', '',
        '| 槽号 | 原名称令牌 | 地图图形 | 头像 | 初始战斗图形 |','|---:|---|---|---|---|']
    lines += [f"| {e['slot_id']} | {' '.join(f'{v:04X}' for v in e['name_token_units'])} | {e['map_resource_id']} | {e['portrait_resource_id']} | {e['battle_resource_id']} |" for e in data['entries']]
    lines += ['', '## 边界与后续','',
        '33 个初始化槽不代表初始队伍已加入 33 人，也不代表全部敌人与特殊角色。未载入真实存档或完整运行普通战斗；节点到实体的桥接与地图坐标/地形查询仍隔离为中性值。二进制快照含固定测试地址，只供证据核对，不应直接复制进移植游戏内存。', '',
        '后续已定位这批姓名的原字形地址与展开规则，见 [姓名原字形](NAME-GLYPHS.md)。Unicode 转录、完整字库范围，以及敌方及特殊角色初始化、存档状态、成长变体和动作含义仍待查。', '',
        '机器数据见 [initial-characters.json](initial-characters.json)。完整包打开 initial-characters/index.html 可并排查看每个槽的三类原图、名称令牌及原始数据快照。','']
    return '\n'.join(lines)


def preview(root,src,data):
    target=src/'initial-characters';known={e['id']:e for e in read(root/'art/library/original-classification.json')['entries']};sections=[]
    for e in data['entries']:
        figures=''.join(f'<figure><img loading="lazy" src="../{known[e[key]]["extraction_relative_image"]}"><figcaption>{label}<br>{e[key]}</figcaption></figure>' for key,label in [('map_resource_id','地图人物'),('portrait_resource_id','头像'),('battle_resource_id','初始战斗图形')])
        codes=' '.join(f'{v:04X}' for v in e['name_token_units'])
        links=' · '.join(f'<a href="{Path(s["file"]).name}">{name} 原始快照</a>' for name,s in e['snapshots'].items())
        sections.append(f'<section><h2>初始化槽 {e["slot_id"]}</h2><p>名称令牌：{codes}（字库映射待查）</p><div class="pair">{figures}</div><p>{links}</p><details><summary>原数据及来源</summary><pre>{json.dumps(e,ensure_ascii=False,indent=2)}</pre></details></section>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>ROM 初始化角色核对</title><style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}.pair{display:flex;gap:20px;flex-wrap:wrap}img{image-rendering:pixelated;max-width:240px;max-height:200px}section{border-bottom:1px solid #555;padding-bottom:20px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>ROM 初始化角色核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../INITIAL-CHARACTERS.md">证据与范围</a></p><p>由原初始化代码读取 ROM 数据；33 个槽不代表初始队伍人数。名称仍为原字形编码，成长、转职及存档变体未覆盖。</p>'''+''.join(sections)+'</html>'
    (target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--rom',type=Path);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1];path=root/'art/library/initial-characters.json'
    if args.check and(args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not(args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes(),args.src);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('INITIAL-CHARACTERS.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('INITIAL-CHARACTERS.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('INITIAL_CHARACTERS: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':main()
