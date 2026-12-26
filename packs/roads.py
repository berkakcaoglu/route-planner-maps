"""OSM çıkarımlarından telefona inen yol karolarını (Valhalla) üretir. Üç adım, her biri ayrı bilgisayarda koşabilir:

    python3 -I roads.py cut <bölge.osm.pbf> <kesik.osm.pbf>                 bölgenin yalnız yolları ve kuralları; yanına <kesik>.json (derece karesi başına ağırlık)
    python3 -I roads.py plan <sınır> <kesik.json> …                         iki kıtayı parçalara böler: [{name, box, cuts}]
    python3 -I roads.py build <çıktı> <batı,güney,doğu,kuzey> <sınırlar.osm.pbf> <kesik.osm.pbf> …
    python3 -I roads.py export <çıktı> <kutu> <hazır karo klasörü>

Kutu 4 derecelik karolara oturur; yalnız içindeki karolar yazılır. Kesikler, kutunun her yanından bir karo ve biraz fazlası (4 + 1 derece) taşan alanı kaplamalıdır:
karolar birbirine düğüm numarasıyla bağlıdır, komşusu eksik verilerle kurulan karo öteki parçadaki eşine uymaz. Pay tam 4 dereceyken otoyol karolarının üçte biri birkaç
düğüm kayıyordu: karonun dış kenarında yarım kalan bağlantı yolu ve vapur iskelesi, çevresindeki yolların sınıfını değiştirir. Her parça, komşu karoların düğüm izini de
yazar; hepsi bitince karşılaştırılır (`seams`).
Bir kıta aynı günün verisinden kurulur; ayrı günlerin karoları karıştırılmaz.

Çıktı: <klasör>/roads/<düzey>/<numara>.gz   düzey 0: 4 derece, otoyollar; 1: 1 derece, ana yollar; 2: 0,25 derece, sokaklar
       <klasör>/seams.json                  karo → düğümlerinin izi

Gerekenler: pip install osmium pyvalhalla numpy; varsa osmium-tool (büyük parçalarda bellek yetsin diye)
"""
import gzip, hashlib, json, math, os, shutil, subprocess, sys, tempfile, time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BIN = os.path.dirname(sys.executable)
ENV = {**os.environ, 'PATH': BIN + os.pathsep + os.environ.get('PATH', '')}  # araçlar birbirini PATH üzerinden arıyor
SIZE = (4, 1, .25)
RIM, NORTH = 1, 2.5  # komşu karonun da dışına taşan pay, derece; boylamların sıklaştığı kuzeyde doğu ve batıya
CORES = os.cpu_count() if os.environ.get('CI') else max(2, os.cpu_count() - 4)
START = time.time()


def say(*a): print(f'[{time.time() - START:6.0f} sn]', *a, flush=True)
def is_road(t): return 'highway' in t or t.get('route') in ('ferry', 'shuttle_train') or t.get('man_made') == 'pier'
def is_rule(t): return t.get('type', '').startswith(('restriction', 'connectivity')) or (t.get('type') == 'route' and t.get('route') in ('road', 'bicycle', 'mtb'))


def wide(box):
    """Kutu, çevresindeki 4 derecelik karolar ve onların kenarında yolların yarım kalmaması için biraz fazlası."""
    w, s, e, n = box; side = SIZE[0] + (NORTH if n > 56 else RIM); up = SIZE[0] + RIM
    return max(-180, w - side), max(-90, s - up), min(180, e + side), min(90, n + up)


def trim(src, out, box=None):
    """(Kutuya değen) yolları noktalarıyla, dönüş yasakları ve yol numaralarıyla birlikte ayırır. Yarım ilişki de alınır; Valhalla eksik üyeyi atlar."""
    import osmium
    BITS = osmium.osm.osm_entity_bits; ways = set(); keys = osmium.filter.KeyFilter('highway', 'route', 'man_made')
    if box:
        w, s, e, n = box
        for o in osmium.FileProcessor(src, BITS.NODE | BITS.WAY).with_locations().with_filter(osmium.filter.EntityFilter(BITS.WAY)).with_filter(keys):
            if is_road(o.tags) and any(p.location.valid() and w <= p.location.lon <= e and s <= p.location.lat <= n for p in o.nodes): ways.add(o.id)
    else: ways.update(o.id for o in osmium.FileProcessor(src, BITS.WAY).with_filter(keys) if is_road(o.tags))
    # Noktaların etiketleri kalmalı: trafik ışığı, dur levhası, bariyer, kapı, gişe ve çıkış numarası noktalarda yazar.
    with osmium.BackReferenceWriter(out, ref_src=src, overwrite=True, remove_tags=False, relation_depth=0) as put:
        for o in osmium.FileProcessor(src, BITS.WAY | BITS.RELATION).with_filter(osmium.filter.KeyFilter('highway', 'route', 'man_made', 'restriction', 'type')):
            if o.id in ways if o.is_way() else is_rule(o.tags) and any(m.type == 'w' and m.ref in ways for m in o.members): put.add(o)
    return len(ways)


def weigh(cut):
    """Derece karesi başına yol noktası sayısı: parçalar bununla eşit bölünür."""
    import osmium
    cells = Counter()
    for o in osmium.FileProcessor(cut, osmium.osm.osm_entity_bits.NODE | osmium.osm.osm_entity_bits.WAY).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.osm_entity_bits.WAY)):
        p = next((n.location for n in o.nodes if n.location.valid()), None)
        if p: cells[f'{math.floor(p.lon)},{math.floor(p.lat)}'] += len(o.nodes)
    return cells


def plan(limit, files):
    """Kutular, kenar paylarıyla birlikte `limit` kadar yol noktasını geçmeyecek biçimde ikiye bölüne bölüne bulunur."""
    load, whose = Counter(), {}
    for f in files:
        for cell, n in json.load(open(f)).items(): c = tuple(map(int, cell.split(','))); load[c] += n; whose.setdefault(c, set()).add(os.path.basename(f)[:-5])
    grid = Counter()
    for (x, y), n in load.items(): grid[(x + 180) // 4, (y + 90) // 4] += n
    def inside(a, b, c, d): return sum(n for (x, y), n in grid.items() if a <= x < c and b <= y < d)
    def split(a, b, c, d):
        cells = [k for k, n in grid.items() if a <= k[0] < c and b <= k[1] < d and n]
        if not cells: return
        a, c = min(x for x, _ in cells), max(x for x, _ in cells) + 1; b, d = min(y for _, y in cells), max(y for _, y in cells) + 1; whole = inside(a - 1, b - 1, c + 1, d + 1)
        if whole <= limit or (c - a == 1 and d - b == 1): yield a, b, c, d, inside(a, b, c, d), whole; return
        # Her kesim yeri denenir; iki yarının paylarıyla birlikte toplamı en az olan seçilir.
        cuts = [((a, b, m, d), (m, b, c, d)) for m in range(a + 1, c)] + [((a, b, c, m), (a, m, c, d)) for m in range(b + 1, d)]
        def cost(pair): return sum(inside(p[0] - 1, p[1] - 1, p[2] + 1, p[3] + 1) ** 1.3 for p in pair)
        for part in min(cuts, key=cost): yield from split(*part)
    blocks = []
    for a, b, c, d, own, whole in split(0, 0, 90, 45):
        box = a * 4 - 180, b * 4 - 90, c * 4 - 180, d * 4 - 90; near = set(); w, s, e, n = wide(box)
        for (x, y), names in whose.items():
            if w - 1 <= x < e + 1 and s - 1 <= y < n + 1: near |= names
        blocks.append({'name': f"{'w' if box[0] < 0 else 'e'}{abs(box[0])}{'s' if box[1] < 0 else 'n'}{abs(box[1])}", 'box': ','.join(map(str, box)), 'own': own, 'load': whole, 'cuts': sorted(near)})
    return sorted(blocks, key=lambda b: -b['load'])


def gather(files, box, work):
    """Kutunun ve kenar payının yolları tek dosyada."""
    area = wide(box); cuts, whole, tool = [], f'{work}/all.osm.pbf', shutil.which('osmium')
    for i, f in enumerate(files):
        cuts.append(f'{work}/{i}.osm.pbf')
        if tool: subprocess.run([tool, 'extract', '--strategy', 'complete_ways', '--bbox', ','.join(map(str, area)), '--overwrite', '-o', cuts[-1], f], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else: trim(f, cuts[-1], area)
        if os.environ.get('CI'): os.remove(f)  # disk dar
    if len(cuts) == 1: return cuts[0]
    # Komşu bölgelerin dosyaları sınırda üst üste biner; aynı yol iki kez girmesin.
    if tool: subprocess.run([tool, 'merge', '--overwrite', '-o', whole, *cuts], check=True, stdout=subprocess.DEVNULL)
    else:
        import osmium
        merge = osmium.MergeInputReader(); [merge.add_file(c) for c in cuts]
        with osmium.SimpleWriter(whole, overwrite=True) as put: merge.apply(put, simplify=True)
    for c in cuts: os.remove(c)
    return whole


def run(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, env=ENV)
    if r.returncode: sys.exit(f'{os.path.basename(cmd[0])}: {(r.stderr or r.stdout)[-2500:]}')
    return r.stdout


def build(pbf, borders, work):
    import speeds
    cfg = json.loads(run(f'{BIN}/valhalla_build_config', '--mjolnir-tile-dir', f'{work}/tiles', '--mjolnir-tile-extract', '')); m = cfg['mjolnir']
    [m.pop(k, None) for k in ('timezone', 'landmarks', 'traffic_extract', 'transit_dir', 'transit_feeds_dir', 'tile_extract')]; m.update(concurrency=CORES, admin=f'{work}/admins.sqlite')
    conf = f'{work}/valhalla.json'; json.dump(cfg, open(conf, 'w')); run(f'{BIN}/valhalla_build_admins', '-c', conf, borders); say('sınırlar hazır')
    run(f'{BIN}/valhalla_build_tiles', '-c', conf, '-e', 'hierarchy', pbf); say('karolar zengin')  # yolun çevresi (kır, kasaba, kent) kenarlara bu aşamada yazılır
    say(speeds.write(f'{work}/tiles', CORES))  # otoyol kısayolları bundan sonra, yeni hızlarla kurulur
    run(f'{BIN}/valhalla_build_tiles', '-c', conf, '-s', 'shortcuts', pbf); return f'{work}/tiles'


def nodes(tile):
    """Karonun düğüm sayısı ve yerlerinin izi: komşu karolar düğüme sırasıyla bağlanır, sırası aynıysa bağ da doğrudur."""
    import numpy as np
    count = int.from_bytes(tile[40:48], 'little') & (1 << 21) - 1; spots = np.frombuffer(tile, '<u8', count * 4, 272)[::4] & (1 << 52) - 1
    return f'{count}:{hashlib.sha1(spots.tobytes()).hexdigest()[:12]}'


def squeeze(job):
    src, dst = job
    with open(src, 'rb') as f: tile = f.read()
    if dst:
        with open(dst, 'wb') as g: g.write(data := gzip.compress(tile, 9, mtime=0))
    return nodes(tile), len(data) if dst else 0


def export(tiles, out, box):
    w, s, e, n = box; jobs, names = [], []
    for root, _, files in os.walk(tiles):
        for f in files:
            if not f.endswith('.gph'): continue
            level, *rest = os.path.relpath(os.path.join(root, f[:-4]), tiles).split(os.sep); number, size = int(''.join(rest)), SIZE[int(level)]
            row, col = divmod(number, round(360 / size)); la, lo = (row + .5) * size - 90, (col + .5) * size - 180; edge = max(size, 1)
            if not (w - edge <= lo < e + edge and s - edge <= la < n + edge): continue
            own = w <= lo < e and s <= la < n; os.makedirs(f'{out}/roads/{level}', exist_ok=True)
            jobs.append((os.path.join(root, f), f'{out}/roads/{level}/{number}.gz' if own else None)); names.append(f"{'' if own else '~'}{level}/{number}")
    with ProcessPoolExecutor(CORES) as pool: done = list(pool.map(squeeze, jobs, chunksize=8))
    json.dump(dict(zip(names, (d[0] for d in done))), open(f'{out}/seams.json', 'w'), separators=(',', ':'))
    return sum(1 for d in done if d[1]), sum(d[1] for d in done)


def seams(files):
    """Parçaların birbirine değdiği karolar iki yanda da aynı düğümlerle mi kurulmuş?"""
    own, seen, wrong = {}, [], []
    for f in files:
        for k, v in json.load(open(f)).items(): own.__setitem__(k, v) if k[0] != '~' else seen.append((k[1:], v, os.path.basename(f)))
    for k, v, f in seen:
        if k in own and own[k] != v: wrong.append((k, f, own[k], v))
    return {'own': len(own), 'checked': sum(k in own for k, _, _ in seen), 'wrong': wrong}


def main():
    what, *rest = sys.argv[1:]
    if what == 'cut': n = trim(rest[0], rest[1]); say(n, 'yol', os.path.getsize(rest[1]) // 1_000_000, 'MB'); cells = weigh(rest[1]); json.dump(cells, open(rest[1].replace('.osm.pbf', '.json'), 'w'), separators=(',', ':')); say(sum(cells.values()), 'nokta')
    elif what == 'plan': print(json.dumps(plan(float(rest[0]), rest[1:])))
    elif what == 'export': say(export(rest[2], rest[0], tuple(map(float, rest[1].split(',')))))
    elif what == 'seams': r = seams(rest); print(json.dumps(r, indent=0)); sys.exit(bool(r['wrong']))
    elif what == 'build':
        out, box, borders, *files = rest; box = tuple(map(float, box.split(','))); os.makedirs(out, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=os.environ.get('WORK')) as work:
            whole = gather(files, box, work); say('yollar toplandı', os.path.getsize(whole) // 1_000_000, 'MB'); tiles = build(whole, borders, work); say('karolar kuruldu'); say(export(tiles, out, box))


if __name__ == '__main__': main()
