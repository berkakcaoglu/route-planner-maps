"""Haritası üretilen iki kıta ve ham verinin geldiği bölgeler.

    python3 -I regions.py make <geofabrik dizini index-v1.json> <regions.json> [boylar.json]
    python3 -I regions.py jobs <regions.json> <en çok MB> [bölge …]     bölgeleri işlere dağıtır: ["a b c", "d", …]
    python3 -I regions.py url <regions.json> <bölge>                    ham verinin adresi, tarihsiz
    python3 -I regions.py ids <regions.json> <america|europe>

Amerika: ABD (Porto Riko ve Virjin Adaları'yla) ve Kanada. Avrupa: Birleşik Krallık, Türkiye, Kıbrıs, Gürcistan, Kanarya ve Azor adaları dahil bütün Avrupa ülkeleri; Rusya yok.
Büyük ülkeler parçalarıyla alınır: hiçbir bölge bir bilgisayarın belleğine sığmayacak kadar büyük olmasın. Her yer tam bir bölgeye düşer.
"""
import json, sys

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
    if what != 'make':
        found = json.load(open(path)); every = {r['id']: r for rows in found.values() for r in rows}
        if what == 'url': return print(every[rest[0]]['url'])
        if what == 'ids': return print(' '.join(r['id'] for r in found[rest[0]]))
        return print(json.dumps(jobs([every[i] for i in rest[1:]] if len(rest) > 1 else list(every.values()), float(rest[0]))))
    found = regions(json.load(open(path))); sizes = json.load(open(rest[1])) if len(rest) > 1 else {}
    for rows in found.values():
        for r in rows: r['mb'] = round(sizes.get(r['id'], 0) / 1e6)
    json.dump(found, open(rest[0], 'w'), indent=0)
    for name, rows in found.items(): print(name, len(rows), 'bölge', len({r['country'] for r in rows}), 'ülke:', ' '.join(sorted({r['country'] for r in rows})), '| ülkesiz:', [r['id'] for r in rows if not r['country']])


if __name__ == '__main__': main()
