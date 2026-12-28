"""Ayrı ayrı kurulan parçalar arasında uzun yolların (vapur hatlarının) iki ucunu birbirine bağlar.

    python3 -I links.py scan <parçalar> <kök adres ya da klasör> <uzun.json> [düzeyler]     bütün yol karolarındaki uzun kenarları toplar
    python3 -I links.py fix  <parçalar> <kök adres ya da klasör> <uzun.json> <site>         karşı ucu yanlış olanları düzeltir; değişen dosyalar ve <parça>.json <site> klasörüne yazılır
    python3 -I links.py stale <parçalar>                                                    0: yol parçalarından biri son bağlamadan beri yenilenmiş; 1: hepsi bağlı
    python3 -I links.py mark  <parçalar>                                                    bağlanan parçaların özetini <parçalar>/links.json'a yazar

Kenar, ucundaki düğümü karosu ve sırasıyla bilir. Parça, çevresindeki bir sıra karoyla birlikte kurulduğundan orada sıralar aynıdır (bkz. roads.seams). Ondan uzağa giden kenarın (Sicilya - Civitavecchia vapuru)
öteki ucu ise bu parçada yalnız başına duran bir düğümdür ve gerçek karoda o sırada bambaşka bir kavşak vardır: yol bir limandan rastgele bir kavşağa atlar. Burada her uzun kenarın eşi, karşı karonun
parçasında aynı OSM yolu, aynı boy ve yer değiştirmiş uçlarla aranır ve kenar ona bağlanır. Eşi olmayan (karşı kıyısı haritada olmayan) kenar, hiç olmayan bir karoya yönlendirilir: hesap onu boş geçer.
"""
import glob, gzip, hashlib, itertools, json, os, sys, time, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import numpy as np

SIZE, FAR = (4, 1, .25), (1, 1, 4)  # karo boyu; parçanın kenar payında kaç karo var (roads.export)
COLUMNS = (90, 360, 1440)
NOWHERE = lambda level: COLUMNS[level] * (COLUMNS[level] // 2) - 1  # kuzey kutbundaki son karo


def fetch(root, name, at=None, size=None):
    if '://' not in root:
        with open(f'{root}/{name}', 'rb') as f:
            if at is None: return f.read()
            f.seek(at); return f.read(size)
    for t in range(8):
        try:
            d = urllib.request.urlopen(urllib.request.Request(root + name, headers={'User-Agent': 'map-pack-builder/1.0', **({'Range': f'bytes={at}-{at + size - 1}'} if at is not None else {})}), timeout=120).read()
            if size is None or len(d) == size: return d
        except Exception as e: err = e
        time.sleep(3 * (t + 1))
    raise SystemExit(f'inmedi: {name} {at} {err}')


def bits(a, start, size): return (a >> np.uint64(start) & np.uint64((1 << size) - 1)).astype(np.int64)


def shape(tile, at):
    """Kenar bilgisi: (OSM yolu, ilk nokta, son nokta)."""
    u = lambda a, n: int.from_bytes(tile[a:a + n], 'little')
    way, second, third = u(at, 4), u(at + 4, 4), u(at + 8, 4); names, size, more = third & 15, third >> 4 & 0xFFFF, third >> 28 & 3
    way |= (second >> 24) << 32; way |= (third >> 20 & 0xFF) << 40 if more > 0 else 0; p, end = at + 12 + names * 4, at + 12 + names * 4 + size; la = lo = 0; first = None
    while p < end:
        both = []
        for _ in (0, 1):
            v = s = 0
            while True:
                b = tile[p]; p += 1; v |= (b & 0x7F) << s; s += 7
                if b < 0x80: break
            both.append(~(v >> 1) if v & 1 else v >> 1)
        la += both[0]; lo += both[1]; first = first or (la, lo)
    return way, first, (la, lo)


def layout(tile):
    u = lambda at, n=8: int.from_bytes(tile[at:at + n], 'little')
    nodes, edges = u(40) & 0x1FFFFF, u(40) >> 21 & 0x1FFFFF; return nodes, edges, 272 + nodes * 32 + (u(48, 4) & 0x3FFFFF) * 8, u(104, 4)


def long_edges(level, number, tile):
    """Karonun, kenar payından uzağa giden kenarları."""
    nodes, edges, at, info = layout(tile)
    if not edges: return []
    D = np.frombuffer(tile, '<u8', edges * 6, at).reshape(-1, 6); end = bits(D[:, 0], 0, 46); wide = COLUMNS[level]; to = end >> 3 & 0x3FFFFF
    far = np.maximum(np.abs(to // wide - number // wide), np.abs(to % wide - number % wide)) > FAR[level]; out = []
    if not far.any(): return out
    N = np.frombuffer(tile, '<u8', nodes * 4, 272).reshape(-1, 4); start = bits(N[:, 1], 0, 21); many = bits(N[:, 1], 21, 7); assert many.sum() == edges, 'karo beklenen biçimde değil'
    for i in np.flatnonzero(far):
        w = [int(v) for v in D[i]]; node = int(np.flatnonzero((start <= i) & (start + many > i))[0]); way, a, b = shape(tile, info + (w[1] & 0x1FFFFFF)); a, b = (a, b) if w[0] >> 61 & 1 else (b, a)
        out.append(dict(level=level, tile=number, node=node, edge=int(i), nth=int(i - start[node]), local=w[5] >> 32 & 127, end=int(end[i]), back=w[0] >> 54 & 127, back_local=w[5] >> 39 & 127, length=w[4] >> 32 & 0xFFFFFF, use=w[2] >> 40 & 63, ahead=w[3] & 0xFFF, behind=w[3] >> 12 & 0xFFF, short=w[5] >> 60 & 1, way=way, a=a, b=b))
    return out


def tiles(files, kind=None):
    """(dosya, düzey, karo, başlangıç, boy)"""
    for f in files:
        if f['kind'] > 2 or (kind is not None and f['kind'] not in kind): continue
        at = 0
        for n, size in zip(itertools.accumulate(f['ids']), f['sizes']): yield f['name'], f['kind'], n, at, size; at += size


def scan_run(job):
    root, name, level, run = job; at = run[0][1]; data = fetch(root, name, at, run[-1][1] + run[-1][2] - at); out = []
    for n, a, size in run:
        for e in long_edges(level, n, gzip.decompress(data[a - at:a - at + size])): out.append({**e, 'file': name})
    return out


def blocks(parts):
    """Yol parçaları: ad → (dosyaları, komşuyla karşılaştırılmış karoları)."""
    out = {}
    for path in sorted(glob.glob(f'{parts}/seams-*.json')):
        name = os.path.basename(path)[6:-5]; out[name] = json.load(open(f'{parts}/{name}.json')), {k.lstrip('~') for k in json.load(open(path))}
    return out


def scan(parts, root, target, kinds=None):
    jobs = []
    for files, _ in blocks(parts).values():
        for (name, level), group in itertools.groupby(tiles(files, kinds), key=lambda t: t[:2]):
            run, size = [], 0
            for _, _, n, at, z in group:
                if run and size + z > 24_000_000: jobs.append((root, name, level, run)); run, size = [], 0
                run.append((n, at, z)); size += z
            if run: jobs.append((root, name, level, run))
    with ProcessPoolExecutor(int(os.environ.get('JOBS', os.cpu_count() or 4))) as pool: out = [e for part in pool.map(scan_run, jobs) for e in part]
    json.dump(out, open(target, 'w'), separators=(',', ':')); print(sum(len(j[3]) for j in jobs), 'karo,', len(out), 'uzun kenar', dict(Counter(f"düzey {e['level']}, {'vapur' if e['use'] == 41 else 'tren' if e['use'] == 43 else 'kısayol' if e['short'] else 'yol'}" for e in out)), flush=True)


def pair(edges, whole):
    """Her uzun kenarın yeni ucu: {(dosya, karo): [(kenar, uç, karşı sıra, karşı yerel sıra)]} ve sayım."""
    near = lambda p, q: abs(p[0] - q[0]) < 4 and abs(p[1] - q[1]) < 4; by, todo, count, lone = defaultdict(list), defaultdict(list), Counter(), []
    for e in edges: by[e['level'], e['way'], e['length'], e['short']].append(e)
    for e in edges:
        mates = [p for p in by[e['level'], e['way'], e['length'], e['short']] if p is not e and near(p['a'], e['b']) and near(p['b'], e['a'])]; sure = f"{e['level']}/{e['end'] >> 3 & 0x3FFFFF}" in whole[e['file']]
        if mates:
            p = next((p for p in mates if p['ahead'] == e['behind']), mates[0]); new = e['level'] | p['tile'] << 3 | p['node'] << 25, p['nth'], p['local']
            count['bağlı' if new == (e['end'], e['back'], e['back_local']) else 'düzeltildi' if not sure else 'karşılaştırılmışken farklı'] += 1
        elif sure: count['eşsiz ama kendi içinde'] += 1; continue
        else: new = e['level'] | NOWHERE(e['level']) << 3, e['back'], e['back_local']; count['karşısı yok'] += 1; lone.append(e)
        if new != (e['end'], e['back'], e['back_local']): todo[e['file'], e['tile']].append((e['edge'], *new))
    return todo, count, lone


def patch(tile, changes):
    tile = bytearray(tile); at = layout(tile)[2]
    for edge, end, back, local in changes:
        p = at + edge * 48; w = int.from_bytes(tile[p:p + 8], 'little'); w = w & ~((1 << 46) - 1) & ~(127 << 54) | end | back << 54; tile[p:p + 8] = w.to_bytes(8, 'little')
        q = p + 40; w = int.from_bytes(tile[q:q + 8], 'little'); w = w & ~(127 << 39) | local << 39; tile[q:q + 8] = w.to_bytes(8, 'little')
    return bytes(tile)


def fix(parts, root, source, site):
    os.makedirs(site, exist_ok=True); whole = blocks(parts); files = {f['name']: f for fs, _ in whole.values() for f in fs}; seen = {f['name']: known for fs, known in whole.values() for f in fs}
    todo, count, lone = pair(json.load(open(source)), seen); print(dict(count), len(todo), 'karo', len({k[0] for k in todo}), 'dosya', flush=True); fresh = {}
    for name in sorted({k[0] for k in todo}):
        f = files[name]; sizes = []; temp = f'{site}/{name}.part'; digest = hashlib.sha256(); at = 0
        with open(temp, 'wb') as put:
            for n, size in zip(itertools.accumulate(f['ids']), f['sizes']):
                data = fetch(root, name, at, size) if '://' not in root else piece(root, name, f, at, size); at += size
                if (name, n) in todo: data = gzip.compress(patch(gzip.decompress(data), todo[name, n]), 9, mtime=0)
                put.write(data); digest.update(data); sizes.append(len(data))
        stem = name[:-4]; stem = stem.rsplit('-', 1)[0] if len(stem.rsplit('-', 1)[1]) == 8 else stem; own = f'{stem}-{digest.hexdigest()[:8]}.bin'; os.replace(temp, f'{site}/{own}'); fresh[name] = {**f, 'name': own, 'sizes': sizes}; print(name, '→', own, flush=True)
    for name, (fs, _) in whole.items():
        if any(f['name'] in fresh for f in fs): json.dump([fresh.get(f['name'], f) for f in fs], open(f'{site}/{name}.json', 'w'), separators=(',', ':'))
    json.dump([{k: e[k] for k in ('level', 'way', 'length', 'use', 'a', 'b')} for e in lone], open(f'{site}/lone.json', 'w'))


CACHE = {}
def piece(root, name, f, at, size):
    """Uzaktaki dosya 64 MB'lık dilimlerle okunur."""
    step = 64_000_000; total = sum(f['sizes']); out = b''
    while size:
        k = at // step
        if CACHE.get('at') != (name, k): CACHE['at'], CACHE['data'] = (name, k), fetch(root, name, k * step, min(step, total - k * step))
        got = CACHE['data'][at - k * step:at - k * step + size]; out += got; at += len(got); size -= len(got)
    return out


def state(parts): return {name: hashlib.sha256(open(f'{parts}/{name}.json', 'rb').read()).hexdigest()[:16] for name in sorted(os.path.basename(p)[6:-5] for p in glob.glob(f'{parts}/seams-*.json'))}


if __name__ == '__main__':
    what, *rest = sys.argv[1:]
    if what == 'scan': scan(*rest[:3], {int(k) for k in rest[3].split(',')} if len(rest) > 3 else None)
    elif what == 'fix': fix(*rest)
    elif what == 'mark': json.dump(state(rest[0]), open(f'{rest[0]}/links.json', 'w'))
    elif what == 'stale': path = f'{rest[0]}/links.json'; sys.exit(os.path.exists(path) and json.load(open(path)) == state(rest[0]))
