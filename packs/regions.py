"""Haritası üretilen iki kıta ve ham verinin geldiği bölgeler.

    python3 -I regions.py make <geofabrik dizini index-v1.json> <regions.json> [boylar.json]
    python3 -I regions.py jobs <regions.json> <en çok MB> [bölge …]     bölgeleri işlere dağıtır: ["a b c", "d", …]
    python3 -I regions.py url <regions.json> <bölge>                    ham verinin adresi, tarihsiz
    python3 -I regions.py country <regions.json> <bölge>                iki harfli ülke kodu
    python3 -I regions.py lands <regions.json> <bölge>                  ülkesi ve dosyasında yerleri geçebilecek küçük komşuları
    python3 -I regions.py ids <regions.json> <america|europe>
    python3 -I regions.py areas <index-v1.json> <regions.json> <ülke sınırları.parquet> <areas.json.gz>     her bölgenin kendi alanı (bkz. own)

Amerika: ABD (Porto Riko ve Virjin Adaları'yla) ve Kanada. Avrupa: Birleşik Krallık, Türkiye, Kıbrıs, Gürcistan, Kanarya ve Azor adaları dahil bütün Avrupa ülkeleri; Rusya yok.
Büyük ülkeler parçalarıyla alınır: hiçbir bölge bir bilgisayarın belleğine sığmayacak kadar büyük olmasın. Her yer tam bir bölgeye düşer.
"""
import gzip, json, sys

GROUPS = {'alps', 'dach', 'britain-and-ireland', 'great-britain', 'us-midwest', 'us-northeast', 'us-pacific', 'us-south', 'us-west'}  # başka bölgelerin toplamı
FAR = {'guadeloupe', 'guyane', 'martinique', 'mayotte', 'reunion', 'bermuda', 'falklands', 'svalbard-janmayen'}  # ülkesi Avrupa'da, kendisi değil
SPLIT = {'france', 'germany', 'italy', 'spain', 'poland', 'netherlands', 'united-kingdom', 'england', 'us', 'canada'}
# Bölgenin ülkesi: adresin yazılışı ve arama buna bakar.
CODE = {'azores': 'pt', 'canary-islands': 'es', 'guernsey-jersey': 'gg', 'isle-of-man': 'im', 'kosovo': 'xk', 'us/puerto-rico': 'pr', 'us/us-virgin-islands': 'vi'}
COUNTRIES = ('AD AL AT AX BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GE GG GI GR HR HU IE IM IS IT JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS SE SI SK SM TR UA VA XK '  # Avrupa
             'US CA PR VI').split()


def regions(index):
    of = {f['properties']['id']: f['properties'] for f in index['features']}; kids = {}
    for f in index['features']: kids.setdefault(f['properties'].get('parent'), []).append(f['properties']['id'])
    box = {f['properties']['id']: f['geometry'] for f in index['features']}
    def leaves(i, code):
        if i in GROUPS or i in FAR: return
        code = CODE.get(i) or (of[i].get('iso3166-1:alpha2') or [code or ''])[0].lower() or code
        if i in SPLIT: yield from (leaf for k in kids[i] for leaf in leaves(k, code)); return
        pts = [p for part in box[i]['coordinates'] for ring in (part if box[i]['type'] == 'MultiPolygon' else [part]) for p in ring]; lo, la = [p[0] for p in pts], [p[1] for p in pts]
        yield {'id': i.replace('/', '-'), 'country': code, 'url': of[i]['urls']['pbf'].replace('-latest.osm.pbf', ''), 'box': [round(v, 3) for v in (min(lo), min(la), max(lo), max(la))]}
    return {'america': [r for i in ('us', 'canada') for r in leaves(i, '')], 'europe': [r for i in (*sorted(kids['europe']), 'canary-islands') for r in leaves(i, '')]}


# Bölgenin dosyasında adresi geçebilecek ülkeler
ALLIES = {'fr': 'FR MC', 'it': 'IT SM VA', 'es': 'ES GI AD', 'gb': 'GB GI', 'ie': 'IE GB', 'gg': 'GG JE GB', 'im': 'IM GB', 'xk': 'XK RS AL', 'rs': 'RS XK', 'pr': 'PR US', 'vi': 'VI US', 'no': 'NO SJ', 'fi': 'FI AX', 'cy': 'CY GB TR', 'mc': 'MC FR', 'ch': 'CH LI', 'li': 'LI CH'}


def own(index, found, borders):
    """Her yerin tek sahibi olsun: bölgenin çizgisinden başka ülkelerin toprağı ve sırası önce gelen bölgeler çıkarılır. Küçük bölge önce gelir (Monako, Fransa'nın güneyinden). Kıyı ve deniz bölgenin çizgisindeki gibi kalır."""
    import duckdb, shapely
    db = duckdb.connect(); db.execute('INSTALL spatial; LOAD spatial'); rows = [r for v in found.values() for r in v]
    land = {c: shapely.make_valid(shapely.simplify(shapely.from_wkb(bytes(g)), .0002)) for c, g in db.execute(f"SELECT country, ST_AsWKB(geometry) FROM '{borders}' WHERE class = 'land'").fetchall()}
    line = {f['properties']['id'].replace('/', '-'): shapely.make_valid(shapely.from_geojson(json.dumps(f['geometry']))) for f in index['features'] if f.get('geometry')}
    order = sorted(rows, key=lambda r: line[r['id']].area); codes, lands = list(land), list(land.values()); tree = shapely.STRtree(lands); out, taken = {}, []
    for r in order:
        shape = line[r['id']]; mine = {r['country'].upper(), *ALLIES.get(r['country'], '').split()} - ({'GB'} if r['country'] in ('ie', 'gg', 'im') and r['id'] != 'ireland-and-northern-ireland' else set())
        if r['country'] in ('mc', 'li', 'pr', 'vi', 'xk'): mine = {r['country'].upper()}
        others = [lands[i] for i in tree.query(shape, 'intersects') if codes[i] not in mine]
        if others: shape = shapely.difference(shape, shapely.union_all(others))
        near = [t for t in taken if shapely.intersects(t, shape)]
        if near: shape = shapely.difference(shape, shapely.union_all(near))
        shape = shapely.make_valid(shape); out[r['id']] = shapely.multipolygons([p for p in shapely.get_parts(shape) if p.geom_type == 'Polygon' and p.area > 1e-9]) if shape.geom_type != 'Polygon' else shape; taken.append(out[r['id']])
    return out


class Area:
    """Bölgenin kendi alanı: `alan(enlemler, boylamlar)` → hangileri bu bölgenin. Ad "bölge" ya da "bölge@batı,güney,doğu,kuzey" (büyük bölgenin bir parçası)."""
    def __init__(self, path, region):
        import shapely
        region, _, box = region.partition('@')
        with gzip.open(path) as f: self.shape = shapely.from_geojson(json.dumps(json.load(f)[region]))
        if box: self.shape = shapely.intersection(self.shape, shapely.box(*map(float, box.split(','))))
        shapely.prepare(self.shape)
    def split(self, la, lo, most):
        """Belleğe sığsın diye: her birinde en çok `most` nokta olan kutular. Kesim çeyrek dereceye oturur, kareler bölünmez."""
        import numpy as np
        keep = self(la, lo); la, lo = la[keep], lo[keep]
        def cut(box, la, lo):
            if len(la) <= most: return [box] if len(la) else []
            tries = []
            for axis, v in ((0, lo), (1, la)):
                at = float(np.clip(np.round(np.median(v) * 4) / 4, np.floor(v.min() * 4) / 4 + .25, np.ceil(v.max() * 4) / 4 - .25)); left = int((v < at).sum())
                if 0 < left < len(v): tries.append((abs(left - len(v) / 2), axis, at))
            if not tries: return [box]
            _, axis, at = min(tries); low = (lo if axis == 0 else la) < at; one, two = list(box), list(box); one[axis + 2] = two[axis] = at
            return cut(tuple(one), la[low], lo[low]) + cut(tuple(two), la[~low], lo[~low])
        return cut((-180., -90., 180., 90.), la, lo)
    def __call__(self, la, lo):
        import shapely
        return shapely.contains_xy(self.shape, lo, la)
    def boxes(self):
        """Alanın kutuları; 180. boylamı geçen bölgenin (Alaska) iki yanı ayrı kutudur."""
        import shapely
        w, s, e, n = self.shape.bounds
        if e - w < 180: return [(w, s, e, n)]
        parts = shapely.get_parts(self.shape); return [tuple(shapely.union_all([p for p in parts if (p.centroid.x < 0) == west]).bounds) for west in (True, False)]


def boxes(args):
    """Komut satırından: `<batı> <güney> <doğu> <kuzey>` ya da `<areas.json.gz>:<bölge>`."""
    return Area(*args[0].rsplit(':', 1)).boxes() if ':' in args[0] else [tuple(float(v) for v in args[:4])]


def jobs(rows, most):
    """Küçük bölgeler bir işte toplanır; büyüğü tek başına koşar."""
    bins = []
    for r in sorted(rows, key=lambda r: -r['mb']):
        home = next((b for b in bins if b[0] + r['mb'] <= most and len(b[1]) < 12), None)
        if home: home[0] += r['mb']; home[1].append(r['id'])
        else: bins.append([r['mb'], [r['id']]])
    return [' '.join(ids) for _, ids in bins]


def main():
    what, path, *rest = sys.argv[1:]
    if what == 'areas':
        import shapely
        found = json.load(open(rest[0])); done = own(json.load(open(path)), found, rest[1])
        with gzip.open(rest[2], 'wt') as f: json.dump({k: json.loads(shapely.to_geojson(shapely.set_precision(v, 1e-5))) for k, v in done.items()}, f, separators=(',', ':'))
        return print(len(done), 'bölge, boş kalan:', [k for k, v in done.items() if v.is_empty])
    if what != 'make':
        found = json.load(open(path)); every = {r['id']: r for rows in found.values() for r in rows}
        if what in ('url', 'country'): return print(every[rest[0]][what])
        if what == 'lands': c = every[rest[0]]['country']; return print(' '.join(dict.fromkeys([c, *ALLIES.get(c, '').lower().split()])))
        if what == 'ids': return print(' '.join(r['id'] for r in found[rest[0]]))
        return print(json.dumps(jobs([every[i] for i in rest[1:]] if len(rest) > 1 else list(every.values()), float(rest[0]))))
    found = regions(json.load(open(path))); sizes = json.load(open(rest[1])) if len(rest) > 1 else {}
    for rows in found.values():
        for r in rows: r['mb'] = round(sizes.get(r['id'], 0) / 1e6)
    json.dump(found, open(rest[0], 'w'), indent=0)
    for name, rows in found.items(): print(name, len(rows), 'bölge', len({r['country'] for r in rows}), 'ülke:', ' '.join(sorted({r['country'] for r in rows})), '| ülkesiz:', [r['id'] for r in rows if not r['country']])


if __name__ == '__main__': main()
