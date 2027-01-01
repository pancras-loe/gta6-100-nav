# -*- coding: utf-8 -*-
"""
从游民星空 GTA6 互动地图同步「全部分类图标」和「路线以外的所有点位」，生成：
  ../gs_extra.js      分类表（名称/分组/数量）+ 额外点位（彩蛋、保险箱、随机黄盒、陨石、载具、武器……）
  ../img/cat-sprite.png 全部分类图标拼成的一张雪碧图（游民原图缩到 48px，加深色描边，在浅色/深色底图上都清楚）

用法（需要 Python 3 + pillow）：
  pip install pillow
  python tools/build_gamersky_extra.py
"""
import os, re, io, json, html, time, urllib.request
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
API = 'https://mapapi.gamersky.com'
MAP_ID = 261
HDRS = {'User-Agent': 'Mozilla/5.0', 'Referer': 'https://www.gamersky.com/', 'Content-Type': 'application/json'}


def post(path, body):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode(), headers=HDRS, method='POST')
    for attempt in range(3):
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))
            if d.get('error'):
                raise RuntimeError(d.get('errorDescription') or d['error'])
            return d
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def get_bytes(url):
    url = 'https:' + url if url.startswith('//') else url
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60).read()


def html_to_text(s):
    s = s or ''
    s = re.sub(r'(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>', '\n', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s).replace('\xa0', ' ')
    s = re.sub(r'[ \t\r\f\v]+', ' ', s)
    s = re.sub(r'\n\s*', '\n', s)
    s = re.sub(r'\n{2,}', '\n', s)
    return s.strip()


def make_icon(raw, size=48):
    # Original gamersky icon, shrunk, with a soft dark outline so transparent icons stay visible on any basemap
    im = Image.open(io.BytesIO(raw)).convert('RGBA')
    inner = size - 6
    im.thumbnail((inner, inner), Image.LANCZOS)
    canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    off = ((size - im.width) // 2, (size - im.height) // 2)
    a = Image.new('L', (size, size), 0)
    a.paste(im.getchannel('A'), off)
    halo = a.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    shadow = Image.new('RGBA', (size, size), (8, 16, 24, 0))
    shadow.putalpha(halo.point(lambda v: min(255, int(v * 0.85))))
    canvas = Image.alpha_composite(canvas, shadow)
    layer = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    layer.paste(im, off)
    return Image.alpha_composite(canvas, layer)


# ---- 1. catalogs ----
m = post('/map/getMap', {'gameMapId': MAP_ID, 'userId': 0})['map']
groups, cats = [], {}
for g in m['landmarkCatalogGroups']:
    ids = []
    for c in g['landmarkCatalogs']:
        cid = int(c['id'])
        ids.append(cid)
        cats[cid] = {'name': c['name'], 'group': g.get('groupName') or '其他', 'count': int(c.get('landmarksCount') or 0), 'icon': c.get('iconUrl') or ''}
    groups.append([g.get('groupName') or '其他', ids])
print('catalogs', len(cats))

# ---- 2. icons -> one sprite sheet ----
CELL, COLS = 48, 12
order, tiles = [], []
for cid, c in cats.items():
    if not c['icon']:
        continue
    try:
        tiles.append(make_icon(get_bytes(c['icon']), CELL)); order.append(cid)
    except Exception as e:
        print('icon failed', cid, c['name'], e)
    time.sleep(0.05)
rows = (len(tiles) + COLS - 1) // COLS
sheet = Image.new('RGBA', (COLS * CELL, rows * CELL), (0, 0, 0, 0))
for k, t in enumerate(tiles):
    sheet.paste(t, ((k % COLS) * CELL, (k // COLS) * CELL), t)
sheet.save(os.path.join(ROOT, 'img', 'cat-sprite.png'), optimize=True)
print('sprite', sheet.size, len(order), 'icons')

# ---- 3. landmarks (all catalogs), minus the ones already in the route data ----
src = open(os.path.join(ROOT, 'all_100_data.js'), encoding='utf-8').read()
route_ids = set(int(x) for x in re.findall(r'\[(\d{5,7}),\d{4,6},"', src.split('const ALL_ITEMS=', 1)[1]))
print('route items', len(route_ids))
ids = list(cats)
extra = []
for i in range(0, len(ids), 8):
    chunk = ids[i:i + 8]
    d = post('/landmark/getLandmarkList', {'gameMapId': MAP_ID, 'keyword': None, 'catalogIdsSelected': chunk,
                                            'userLabelTypeName': None, 'userId': 0, 'isConditionNoneEnable': False})
    for L in d['landmarks']:
        if int(L['id']) in route_ids or L.get('regionType') not in (0, None):
            continue
        extra.append([int(L['id']), int(L['landmarkCatalogId']), L.get('name') or '', round(float(L['x']), 6), round(float(L['y']), 6),
                      html_to_text(L.get('description')), 1 if L.get('bestLandmark') else 0])
    time.sleep(0.3)
extra.sort(key=lambda r: (r[1], r[0]))
print('extra landmarks', len(extra))

# ---- 4. write gs_extra.js ----
js = ('// 游民星空 GTA6 互动地图：全部分类 + 路线以外的点位（彩蛋、保险箱、黄盒、陨石、载具、武器、商店……）\n'
      '// 重新生成：python tools/build_gamersky_extra.py    同步时间：' + time.strftime('%Y-%m-%d') + '\n'
      'const GS_SPRITE=' + json.dumps({'url': 'img/cat-sprite.png', 'cell': CELL, 'cols': COLS, 'rows': rows, 'order': order}, separators=(',', ':')) + ';\n'
      'const GS_GROUPS=' + json.dumps(groups, ensure_ascii=False, separators=(',', ':')) + ';\n'
      'const GS_CATS=' + json.dumps({str(k): [v['name'], v['group'], v['count']] for k, v in cats.items()}, ensure_ascii=False, separators=(',', ':')) + ';\n'
      '// [id, catalogId, name, x(lng), y(lat), description, best]\n'
      'const GS_EXTRA=' + json.dumps(extra, ensure_ascii=False, separators=(',', ':')) + ';\n')
open(os.path.join(ROOT, 'gs_extra.js'), 'w', encoding='utf-8').write(js)
print('wrote gs_extra.js', len(js), 'bytes')
