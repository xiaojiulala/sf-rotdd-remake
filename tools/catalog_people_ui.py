#!/usr/bin/env python3
"""Inventory native graphic selectors and UI families without guessing identities."""
import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path
import struct

try:
    from .classify_original_assets import read, digest
    from .investigate_original_gaps import LoaderProbe
except ImportError:
    from classify_original_assets import read, digest
    from investigate_original_gaps import LoaderProbe


UI_TYPES = {
    0x1F8FF4: ('copyright', '版权标识'), 0x1FB2EC: ('panel', '浅蓝圆角面板'),
    0x320028: ('panel', '白紫边框组件'), 0x59F72C: ('icon_family', '金色方框图标组'),
    0x5A7DF8: ('icon_family', '金色符号图标组 A'), 0x5AE8A0: ('icon_family', '金色头像符号组'),
    0x5AF600: ('icon_family', '金色符号图标组 B'), 0x5B8878: ('cursor_family', '白色指向标组'),
    0x5B9170: ('color_ramp', '灰阶色带'), 0x5B9568: ('color_ramp', '彩色色带'),
    0x648DB0: ('card_frame', '银色卡框与红蓝装饰'), 0x6D7DD0: ('title_logo', '标题标志'),
    0x6E12FC: ('title_logo', '小型标题标志'), 0x6E2C34: ('panel', '金色装饰纸面'),
    0x6E39D0: ('prerendered_text', '金色牌面上的预绘文字组'),
    0x6E48A4: ('credits', '发行与制作标识'), 0x6E4E44: ('copyright', '版权标识'),
}
SELECTORS = [('map', 0x8003E40, 176, range(6)), ('portrait', 0x8019AD4, 160, range(2))]


def native_selectors(rom, known):
    """Run selection up to first sprite load, stubbing only engine services.

    Getter return values are test inputs; they do not establish playable states.
    Stop at an extra runtime-manager dependency instead of inventing its state.
    """
    from unicorn import UC_HOOK_CODE
    probe = LoaderProbe(rom)
    current = {}

    def hook(cpu, address, size, unused):
        if address == 0x800B144:
            current['status'] = 'requires_extra_runtime_state'
            cpu.reg_write(probe.pc, 0x3000000)
            return
        if address in (0x801A0A8, 0x800550C):
            current['status'] = 'no_sprite_load'
            cpu.reg_write(probe.pc, 0x3000000)
            return
        if address == 0x803577C:
            cpu.reg_write(probe.regs[0], 0x2008000)
        elif address == 0x8073D2C:
            cpu.reg_write(probe.regs[0], current['getter_return'])
        elif address in (0x8000440, 0x801829C):
            cpu.reg_write(probe.regs[0], 0x200A000)
        elif address == 0x801868C:
            offset = cpu.reg_read(probe.regs[1]) - 0x8000000
            if offset not in known:
                raise ValueError(f'unknown selected sprite: {offset:08X}')
            current.update(status='sprite_load_captured', resource_id=known[offset]['id'])
            cpu.reg_write(probe.pc, 0x3000000)
            return
        cpu.reg_write(probe.pc, cpu.reg_read(probe.lr))

    for address in (0x803577C, 0x8073D2C, 0x8000440, 0x801829C, 0x801868C,
                    0x801A0A8, 0x800550C, 0x800B144):
        probe.cpu.hook_add(UC_HOOK_CODE, hook, begin=address, end=address)
    probe.cpu.mem_write(0x2008000, struct.pack('<I', 0x2009000))
    result = []
    for kind, entry, count, values in SELECTORS:
        for value in values:
            for selector in range(count):
                current = dict(kind=kind, selector_id=selector, getter_return=value,
                               official_name=None, cross_family_identity=None)
                probe.cpu.mem_write(0x2004000, bytes(0x200))
                probe.cpu.mem_write(0x20040BC, b'\xff'*4)
                for register, argument in zip(probe.regs, (0x2004000, selector, 0, 0)):
                    probe.cpu.reg_write(register, argument)
                probe.cpu.reg_write(probe.sp, 0x3007000)
                probe.cpu.reg_write(probe.lr, 0x3000001)
                probe.cpu.emu_start(entry | 1, 0x3000000, count=2000)
                if probe.cpu.reg_read(probe.pc) != 0x3000000 or 'status' not in current:
                    raise ValueError(f'selector did not reach an accounted boundary: {current}')
                result.append(current)
    return result


def aligned_references(rom, known):
    """Aligned words equal to sprite addresses; not all are executed pointers."""
    return [{'word_rom_offset': offset, 'resource_id': known[value-0x8000000]['id']}
            for offset in range(0, len(rom)-3, 4)
            if (value := struct.unpack_from('<I', rom, offset)[0])-0x8000000 in known]


def build(root, rom):
    source = root/'art/library/original-classification.json'
    classified = read(source)
    if hashlib.sha256(rom).hexdigest() != classified['rom_sha256']:
        raise ValueError('ROM hash differs from original classification')
    known = {e['rom_offset']: e for e in classified['entries'] if e['kind'] == 'sprite'}
    ui = [dict(resource_id=e['id'], rom_offset=e['rom_offset'],
               subtype=UI_TYPES[e['rom_offset']][0], visual_description=UI_TYPES[e['rom_offset']][1],
               evidence='first_frame_visual_review', form_count=e['form_count'],
               assembly_rule=None, font_glyph_mapping=None,
               image=e['extraction_relative_image'])
          for e in known.values() if e['category'] == 'ui']
    selectors = native_selectors(rom, known)
    candidates = []
    for index in range(137):
        offset = 0x7ABF4+index*4
        pointer = struct.unpack_from('<I', rom, offset)[0]-0x8000000
        if pointer == -0x8000000:
            candidates.append(dict(index=index, word_rom_offset=offset, resource_id=None))
            continue
        if pointer not in known or known[pointer]['category'] != 'battle_actor':
            raise ValueError('battle pointer run no longer matches classification')
        candidates.append(dict(index=index, word_rom_offset=offset, resource_id=known[pointer]['id']))
    return dict(schema_version=1, rom_sha256=classified['rom_sha256'],
                classification_sha256=digest(source),
                native_code_sha256=[dict(start=a, end=b, sha256=hashlib.sha256(rom[a:b]).hexdigest())
                                    for a,b in [(0x3E40,0x552C),(0x19AD4,0x1A0D8)]],
                probe_contract=dict(map_getter_returns=list(range(6)), portrait_getter_returns=[0,1],
                    object_cc=0, stop='first_sprite_load_or_accounted_boundary',
                    scene_feasibility_verified=False, same_selector_id_means_same_person=False,
                    engine_services_stubbed=['global_manager','getter_method','allocation','sprite_init'],
                    extra_runtime_dependency='0x0800B144 is not stubbed; affected selectors remain unresolved'),
                summary=dict(selector_cases=len(selectors),
                    statuses=dict(sorted(Counter(r['status'] for r in selectors).items())),
                    distinct_selected_resources=len({r['resource_id'] for r in selectors if 'resource_id' in r}),
                    ui_groups=len(ui), ui_forms=sum(e['form_count'] for e in ui),
                    battle_pointer_candidates=sum(r['resource_id'] is not None for r in candidates)),
                selectors=selectors, ui=ui,
                battle_pointer_run=dict(evidence='aligned_known_battle_sprite_addresses_with_zero_slots',
                    consumer_verified=False, identity_mapping_verified=False, entries=candidates),
                aligned_word_references=aligned_references(rom, known),
                coverage=[
                    dict(area='人物形象与头像', status='partial', remaining='编号到姓名、职业、战斗形象的身份关联；编号 70 的额外状态；动作语义'),
                    dict(area='地图', status='partial', remaining='累计事件状态、通行与遮挡、出口及镜头边界'),
                    dict(area='界面', status='partial', remaining='全形态用途、拼装规则、窗口伸缩与运行时文字布局'),
                    dict(area='字体', status='unresolved', remaining='定位真实字库、字形规格、编码映射；预绘文字不能算字库'),
                    dict(area='物品与特效', status='partial', remaining='名称、菜单用途、效果组合及触发时序'),
                    dict(area='文本与音频', status='not_inventoried', remaining='对白、控制码、音乐、音效、调用关系')])


def validate(root, data):
    classified_path = root/'art/library/original-classification.json'
    classified = read(classified_path)
    if data['schema_version'] != 1 or data['classification_sha256'] != digest(classified_path):
        raise ValueError('stale people/UI classification reference')
    if data['rom_sha256'] != classified['rom_sha256']:
        raise ValueError('ROM identity mismatch')
    known = {e['id']: e for e in classified['entries'] if e['kind']=='sprite'}
    expected={(kind, i, v) for kind, _, count, values in SELECTORS for i in range(count) for v in values}
    actual={(r['kind'],r['selector_id'],r['getter_return']) for r in data['selectors']}
    if actual != expected or len(actual) != len(data['selectors']):
        raise ValueError('selector coverage mismatch')
    for r in data['selectors']:
        if r['official_name'] is not None or r['cross_family_identity'] is not None:
            raise ValueError('identity requires separate evidence')
        if r['status'] not in ('sprite_load_captured','no_sprite_load','requires_extra_runtime_state'):
            raise ValueError('unknown selector result')
        if (r['status']=='sprite_load_captured') != ('resource_id' in r):
            raise ValueError('invalid selector resource status')
        if 'resource_id' in r and r['resource_id'] not in known:
            raise ValueError('unknown selector resource')
    if {r['resource_id'] for r in data['ui']} != {k for k,v in known.items() if v['category']=='ui'}:
        raise ValueError('UI coverage mismatch')
    for r in data['ui']:
        if r['form_count'] != known[r['resource_id']]['form_count'] or r['assembly_rule'] is not None:
            raise ValueError('UI form count or unsupported assembly rule')
    expected_summary=dict(selector_cases=len(actual),
        statuses=dict(sorted(Counter(r['status'] for r in data['selectors']).items())),
        distinct_selected_resources=len({r['resource_id'] for r in data['selectors'] if 'resource_id' in r}),
        ui_groups=len(data['ui']), ui_forms=sum(e['form_count'] for e in data['ui']),
        battle_pointer_candidates=sum(r['resource_id'] is not None for r in data['battle_pointer_run']['entries']))
    if data['summary'] != expected_summary:
        raise ValueError('stale summary')
    if data['probe_contract']['same_selector_id_means_same_person'] or data['battle_pointer_run']['consumer_verified']:
        raise ValueError('unsupported identity or consumer claim')
    run=data['battle_pointer_run']['entries']
    if len(run)!=137 or [r['index'] for r in run if r['resource_id'] is None]!=[46,62,65,72]:
        raise ValueError('battle pointer empty slots were lost')
    for i,r in enumerate(run):
        if r['index']!=i or r['word_rom_offset']!=0x7ABF4+i*4:
            raise ValueError('battle pointer slot was renumbered')
        if r['resource_id'] is not None and known.get(r['resource_id'],{}).get('category')!='battle_actor':
            raise ValueError('unknown battle sprite reference')
    if any(r['resource_id'] not in known or r['word_rom_offset']%4 for r in data['aligned_word_references']):
        raise ValueError('invalid aligned reference')


def report(data):
    s=data['summary']
    lines=['# 人物编号与界面整理', '',
        f"执行原生地图形象与头像选择器，共 {s['selector_cases']} 个输入用例；捕获 {s['distinct_selected_resources']} 个不同图形资源。", '',
        '地图选择器：`0x08003E40`，编号 0–175，getter 返回值测试 0–5。头像选择器：`0x08019AD4`，编号 0–159，getter 返回值测试 0/1。', '',
        '这是隔离执行的加载分支证据。getter 测试值不代表已证实的职业或剧情状态，地图与头像编号不能按相同数字直接配成人物。对象 +0xCC 固定为零，其他运行分支尚未覆盖。', '',
        '| 结果 | 用例数 |','|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in s['statuses'].items()]
    lines += ['', '地图与头像的编号 70 依赖额外运行管理器，暂不假定返回值。no_sprite_load 表示本次输入未选择图形，不能据此删除任何素材。', '',
        'ROM `0x0007ABF4` 起候选表包含 137 个槽：133 个已知战斗精灵地址、4 个零指针，空槽保持原位置。该地址串不能视为单一人物表；其中部分槽的原生加载规则已继续验证，见 [战斗图形加载核对](BATTLE-GRAPHICS.md)。人物身份仍待核对。', '',
        '## 界面分组', '', f"{s['ui_groups']} 组、{s['ui_forms']} 张形态图。以下细类来自首帧外观核对，全形态缩略表供后续逐帧复核；拼装、九宫格与字体映射均未推定。", '',
        '| 资源 | 细类 | 外观描述 | 形态数 |','|---|---|---|---:|']
    lines += [f"| {e['resource_id']} | {e['subtype']} | {e['visual_description']} | {e['form_count']} |" for e in data['ui']]
    lines += ['', '## 素材覆盖台账', '', '| 范围 | 状态 | 仍需整理 |','|---|---|---|']
    lines += [f"| {r['area']} | {r['status']} | {r['remaining']} |" for r in data['coverage']]
    lines += ['', '本表记录这批选择器核对时的覆盖状态。后续已定位初始化姓名使用的真实字形及原展开函数，见 [姓名原字形](NAME-GLYPHS.md)；完整字库范围和 Unicode 映射仍待清点。早期疑似字库的无效试排不纳入正式资产。', '',
              '机器数据见 [people-ui.json](people-ui.json)。完整整理包内打开 people-ui/index.html 可按加载编号核对原图，并检查界面全部形态。', '']
    return '\n'.join(lines)


def preview(src, data):
    from PIL import Image, ImageDraw
    target=src/'people-ui';target.mkdir(parents=True,exist_ok=True)
    entries=read(Path(__file__).resolve().parents[1]/'art/library/original-classification.json')['entries']
    known={e['id']:e for e in entries}
    rows=[]
    for item in data['ui']:
        entry=known[item['resource_id']];count=item['form_count'];cols=8;cell=120
        sheet=Image.new('RGB',(cols*cell,((count+cols-1)//cols)*cell),'#383c48')
        draw=ImageDraw.Draw(sheet)
        for index in range(count):
            path=src/entry['extraction_relative_path']/f'forms/form_{index:04d}.png'
            im=Image.open(path).convert('RGBA');im.thumbnail((112,94),Image.Resampling.NEAREST)
            x=index%cols*cell;y=index//cols*cell
            sheet.paste(im,(x+(cell-im.width)//2,y+20),im)
            draw.text((x+4,y+3),f'FORM {index:04d}',fill='white')
        name=f"{item['rom_offset']:08X}.png";sheet.save(target/name)
        rows.append(f'<h3>{html.escape(item["visual_description"])} / {item["resource_id"]}</h3><img class="sheet" loading="lazy" src="{name}">')
    cases=[]
    for row in data['selectors']:
        img=''
        if 'resource_id' in row:
            entry=known[row['resource_id']]
            img=f'<img loading="lazy" src="../{entry["extraction_relative_image"]}"> {row["resource_id"]}'
        cases.append(f'<tr><td>{row["kind"]}</td><td>{row["selector_id"]}</td><td>{row["getter_return"]}</td><td>{row["status"]}</td><td>{img}</td></tr>')
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>人物编号与界面核对</title>
<style>body{background:#202430;color:#eee;font:16px sans-serif;padding:24px}a{color:#9bd}img{image-rendering:pixelated;vertical-align:middle;max-width:100%}.sheet{width:960px}td{padding:5px;border-bottom:1px solid #555}td img{max-width:100px;max-height:100px}</style>
<h1>人物编号与界面核对</h1><p><a href="../index.html">返回全素材库</a> · <a href="../PEOPLE-UI.md">证据与覆盖台账</a></p>
<p>编号和 getter 测试值仅用于记录原加载分支，尚未确认人物姓名。地图与头像不能按同编号自动配对。界面全形态缩略表用于复核，布局拼装规则待查。</p>'''
    page+=''.join(rows)+'<details><summary>展开全部加载用例与原图</summary><table><tr><th>选择器</th><th>编号</th><th>getter 测试值</th><th>结果</th><th>原图</th></tr>'+''.join(cases)+'</table></details></html>'
    (target/'index.html').write_text(page,encoding='utf-8')
    (target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rom',type=Path)
    parser.add_argument('--src',type=Path)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1];path=root/'art/library/people-ui.json'
    if args.check and (args.rom or args.src):parser.error('--check does not accept ROM/source')
    if not args.check and not (args.rom and args.src):parser.error('--rom and --src required')
    data=read(path) if args.check else build(root,args.rom.read_bytes())
    validate(root,data);text=report(data)
    if args.check:
        if path.with_name('PEOPLE-UI.md').read_text(encoding='utf-8')!=text:raise ValueError('stale report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        path.with_name('PEOPLE-UI.md').write_text(text,encoding='utf-8');preview(args.src,data)
    print('PEOPLE_UI: PASSED '+json.dumps(data['summary'],sort_keys=True))


if __name__=='__main__':
    main()
