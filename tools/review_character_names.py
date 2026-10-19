#!/usr/bin/env python3
"""Link explicitly reviewed glyph transcriptions to ROM-backed character slots."""
import argparse
from collections import defaultdict
import hashlib
import html
import json
from pathlib import Path
try:
    from .catalog_people_ui import read,digest
except ImportError:
    from catalog_people_ui import read,digest

PENDING='needs_review'
REVIEWED='visual_transcription'

def validate_reviews(root,reviews):
    source=read(root/'art/library/name-glyphs.json')
    if reviews['schema_version']!=1 or reviews['source_sha256']!=digest(root/'art/library/name-glyphs.json'):raise ValueError('stale transcription source')
    contract=reviews['contract']
    if contract['method']!='direct_visual_review_of_extracted_glyph_pixels' or contract['original_unicode_table_recovered'] or contract['independent_human_review_completed']:raise ValueError('unsupported transcription provenance')
    expected={g['token']:g for g in source['glyphs']}
    if [r['token'] for r in reviews['glyph_reviews']]!=list(expected):raise ValueError('transcription glyph coverage mismatch')
    for r in reviews['glyph_reviews']:
        raw=bytes.fromhex(expected[r['token']]['raw_hex'])
        if r['raw_sha256']!=hashlib.sha256(raw).hexdigest():raise ValueError('transcription glyph evidence mismatch')
        if r['status']==REVIEWED:
            if not isinstance(r['unicode'],str) or len(r['unicode'])!=1 or r['candidates']:raise ValueError('invalid reviewed transcription')
        elif r['status']==PENDING:
            if r['unicode'] is not None or not r['note']:raise ValueError('pending glyph cannot have accepted Unicode')
        else:raise ValueError('unknown transcription status')

def build(root):
    reviews=read(root/'art/library/name-transcriptions.json');validate_reviews(root,reviews)
    glyphs={r['token']:r for r in reviews['glyph_reviews']}
    people=read(root/'art/library/initial-characters.json');names=read(root/'art/library/name-glyphs.json')
    entries=[]
    for p,n in zip(people['entries'],names['names']):
        if p['slot_id']!=n['slot_id'] or p['name_token_units']!=n['name_token_units']:raise ValueError('name/slot source mismatch')
        tokens=p['name_token_units'];unresolved=[t for t in tokens if glyphs[t]['status']==PENDING]
        display=''.join(glyphs[t]['unicode'] if glyphs[t]['status']==REVIEWED else '□' for t in tokens)
        entries.append(dict(slot_id=p['slot_id'],name_string_id=p['name_string_id'],name_token_units=tokens,
            display_transcription=display,unicode_transcription=None if unresolved else display,
            transcription_status='partial' if unresolved else 'complete_visual_transcription',
            unresolved_tokens=unresolved,name_image=n['image'],
            map_resource_id=p['map_resource_id'],portrait_resource_id=p['portrait_resource_id'],battle_resource_id=p['battle_resource_id']))
    return dict(schema_version=1,rom_sha256=people['rom_sha256'],
        initial_characters_sha256=digest(root/'art/library/initial-characters.json'),name_glyphs_sha256=digest(root/'art/library/name-glyphs.json'),
        transcription_reviews_sha256=digest(root/'art/library/name-transcriptions.json'),
        contract=dict(association='original initialized manager and native selectors; initial slots only',
            transcription_method='visual review of original 12x12 glyphs; not recovered Unicode encoding',
            unresolved_display_placeholder='□',party_membership_verified=False,all_runtime_variants_verified=False,
            official_name_standardization_verified=False,demo_actor_assignments_changed=False),
        summary=dict(initial_slots=len(entries),complete_visual_transcriptions=sum(not e['unresolved_tokens'] for e in entries),
            partial_transcriptions=sum(bool(e['unresolved_tokens']) for e in entries),
            transcribed_glyphs=sum(r['status']==REVIEWED for r in glyphs.values()),pending_glyphs=sum(r['status']==PENDING for r in glyphs.values()),
            resource_associations=len(entries)*3),entries=entries)

def validate(root,data):
    expected=build(root)
    if data!=expected:raise ValueError('stale or unsupported character name associations')

def report(data):
    s=data['summary'];lines=['# 姓名文字与人物素材关联','',
        f"33 个初始化槽中，{s['complete_visual_transcriptions']} 个已有完整视觉转录，{s['partial_transcriptions']} 个保留部分转录。逐字转录 {s['transcribed_glyphs']} 个字形，另有 {s['pending_glyphs']} 个待核对。",'',
        '转录直接观察原 ROM 的 12×12 字形，由 Codex 进行视觉核对；尚未经独立人工复核，也未恢复游戏的 Unicode 编码表。它们是可追溯的视觉转录，不是按官方角色表反填的姓名。', '',
        '每项保留名称字符串号、原令牌、姓名原图以及同一初始化槽的地图人物、头像、初始战斗图形。待核对字形显示为 □，候选只留在审核记录中，不作为已确认文字检索。', '',
        '| 槽号 | 视觉转录 | 状态 | 待核对令牌 |','|---:|---|---|---|']
    lines += [f"| {e['slot_id']} | {e['display_transcription']} | {e['transcription_status']} | {' '.join(f'{t:04X}' for t in e['unresolved_tokens']) or '—'} |" for e in data['entries']]
    lines += ['', '## 使用范围', '',
        '关联只覆盖 ROM 初始化状态。相同资源可能在运行时被复用；不据此推定全部成长、转职、敌人或特殊角色。素材库中的 Demo 外观标签保留原用途记录，不自动改成这些姓名，也不修改游戏中的角色分配。', '',
        '完整整理包 character-names/index.html 支持按已转录文字、槽号、令牌、资源编号和状态筛选，并排显示姓名原图与三类人物原图。主素材查看页也可搜索转录文字。', '',
        '审核输入见 [name-transcriptions.json](name-transcriptions.json)，生成关联见 [character-names.json](character-names.json)。修订单字转录后重新生成即可同步全部引用该字形的姓名。逐字复核页保留全部原像素和注释；复核修订记录在审核输入的 review_history 中，包含旧状态、旧读法与原字节 SHA，不把修订当成编码表恢复。','']
    return '\n'.join(lines)

def preview(root,src,data):
    classified=read(root/'art/library/original-classification.json');known={e['id']:e for e in classified['entries']}
    reviews=read(root/'art/library/name-transcriptions.json');pending=[r for r in reviews['glyph_reviews'] if r['status']==PENDING]
    glyphs={g['token']:g for g in read(root/'art/library/name-glyphs.json')['glyphs']};sections=[]
    for e in data['entries']:
        terms=f'{e["slot_id"]} {e["display_transcription"]} {e["transcription_status"]} '+ ' '.join(f'{t:04X}' for t in e['name_token_units'])+' '+' '.join(e[k] for k in ('map_resource_id','portrait_resource_id','battle_resource_id'))
        figures=''.join(f'<figure><img loading="lazy" src="../{known[e[key]]["extraction_relative_image"]}"><figcaption>{label}<br>{e[key]}</figcaption></figure>' for key,label in [('map_resource_id','地图人物'),('portrait_resource_id','头像'),('battle_resource_id','初始战斗图形')])
        sections.append(f'<section id="slot-{e["slot_id"]}" data-search="{html.escape(terms,quote=True)}"><h2>槽 {e["slot_id"]} · {html.escape(e["display_transcription"])}</h2><p>{e["transcription_status"]} · 原令牌：{" ".join(f"{t:04X}" for t in e["name_token_units"])}</p><img class="name" alt="槽 {e["slot_id"]} 的原姓名字形" src="../{e["name_image"]}"><div class="pair">{figures}</div><details><summary>来源记录</summary><pre>{html.escape(json.dumps(e,ensure_ascii=False,indent=2))}</pre></details></section>')
    rows=''.join(f'<tr><td>{r["token"]:04X}</td><td><img class="glyph" src="../{glyphs[r["token"]]["image"]}"></td><td>{html.escape(" / ".join(r["candidates"]))}</td><td>{html.escape(r["note"])}</td></tr>' for r in pending)
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>姓名与人物素材核对</title><style>body{font:16px sans-serif;padding:24px;background:#eee}a{color:#235b82}.pair{display:flex;gap:20px;flex-wrap:wrap}img{image-rendering:pixelated;max-width:240px;max-height:220px}.name{height:36px;max-width:none}.glyph{width:72px}section{border-bottom:1px solid #aaa;padding:20px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}td{padding:10px}input{padding:10px;width:min(600px,90%)}[hidden]{display:none}</style><h1>姓名与人物素材核对</h1><p><a href="../index.html">返回素材库</a> · <a href="../CHARACTER-NAMES.md">转录依据与范围</a></p><p>直接观察原字形的视觉转录，尚未独立人工复核；□ 表示待核对，候选不等于确认文字。这里只关联初始化槽，不推定运行时变体，也不修改 Demo 人物用途。</p><label>检索姓名、槽号、令牌或图形编号 <input id="query" type="search"></label><p id="count"></p><div id="entries">'''+''.join(sections)+'''</div><h2>待核对字形</h2><table><tr><th>令牌</th><th>原图</th><th>候选（未采纳）</th><th>说明</th></tr>'''+rows+'''</table><script>
const query=document.getElementById('query'),entries=[...document.querySelectorAll('section[data-search]')];
function filter(){const q=query.value.trim().toLowerCase();let visible=0;for(const entry of entries){entry.hidden=!!q&&!entry.dataset.search.toLowerCase().includes(q);if(!entry.hidden)visible++}document.getElementById('count').textContent=`显示 ${visible} / ${entries.length} 个初始化槽`}
query.addEventListener('input',filter);filter();
</script></html>'''
    all_rows=''.join(f'<tr><td>{r["token"]:04X}</td><td><img class="glyph" loading="lazy" src="../{glyphs[r["token"]]["image"]}"></td><td>{html.escape(r["unicode"] or "□")}</td><td>{html.escape(r["status"])}</td><td>{html.escape(r["note"])}</td></tr>' for r in reviews['glyph_reviews'])
    review_section=f'<details id="glyph-reviews"><summary>逐字原像素与视觉转录（{len(reviews["glyph_reviews"])}）</summary><p>仅为视觉转录，未恢复原 Unicode 表，尚未独立人工复核。</p><table><tr><th>令牌</th><th>原像素</th><th>转录</th><th>状态</th><th>复核说明</th></tr>{all_rows}</table></details>'
    page=page.replace('</table><script>','</table>'+review_section+'<script>',1)
    if not pending:page=page.replace('<h2>待核对字形</h2>','<h2>待核对字形</h2><p>本轮初始化姓名字形没有待核对项；完整字库范围与编码表仍待研究。</p>',1)
    target=src/'character-names';target.mkdir(parents=True,exist_ok=True);(target/'index.html').write_text(page,encoding='utf-8');(target/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--src',type=Path);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    if args.check and args.src:parser.error('--check does not accept source')
    if not args.check and not args.src:parser.error('--src required')
    root=Path(__file__).resolve().parents[1];path=root/'art/library/character-names.json'
    data=read(path) if args.check else build(root);validate(root,data);text=report(data)
    if args.check:
        if path.with_name('CHARACTER-NAMES.md').read_text(encoding='utf-8')!=text:raise ValueError('stale character names report')
    else:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');path.with_name('CHARACTER-NAMES.md').write_text(text,encoding='utf-8');preview(root,args.src,data)
    print('CHARACTER_NAMES: PASSED '+json.dumps(data['summary'],sort_keys=True))

if __name__=='__main__':main()
