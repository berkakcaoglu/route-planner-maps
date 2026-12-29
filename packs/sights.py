"""Gezi yerleri: müze, kale, ören yeri, şelale, plaj, anıt, stat… Wikidata'dan (CC0) toplanır, haritada olmayanlar eklenir.

    python3 -I sights.py fetch <klasör> [ülke …]      → <klasör>/<ülke>-wd.jsonl.gz (yarım kalırsa kaldığı yerden sürer)

OSM'deki yerlerin çoğunda Wikidata numarası yazar: numarası haritada olan yer yeniden eklenmez, yalnız öteki dillerdeki adları aranır olur.
"""
import gzip, json, math, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdict

AGENT = {'User-Agent': 'map-pack-builder/1.0', 'Accept': 'application/sparql-results+json'}
# Ülke → Wikidata numarası ve yerel dilleri; ilk dil ekranda yazan addır.
LANDS = {k: (q, l.split()) for k, q, l in (x.split(':') for x in 'tr:Q43:tr|gb:Q145:en cy|us:Q30:en es|ca:Q16:en fr|de:Q183:de|fr:Q142:fr|it:Q38:it de|es:Q29:es ca eu gl|gr:Q41:el|nl:Q55:nl|be:Q31:nl fr de|at:Q40:de|ch:Q39:de fr it|pt:Q45:pt|pl:Q36:pl|cz:Q213:cs|sk:Q214:sk|hu:Q28:hu|ro:Q218:ro|bg:Q219:bg|hr:Q224:hr|si:Q215:sl|rs:Q403:sr|ba:Q225:bs hr sr|me:Q236:sr|mk:Q221:mk|al:Q222:sq|xk:Q1246:sq sr|se:Q34:sv|no:Q20:nb nn|dk:Q35:da|fi:Q33:fi sv|is:Q189:is|ie:Q27:en ga|ee:Q191:et|lv:Q211:lv|lt:Q37:lt|by:Q184:be ru|ua:Q212:uk|md:Q217:ro|ge:Q230:ka|cy:Q229:el|mt:Q233:mt|lu:Q32:fr de lb|mc:Q235:fr|ad:Q228:ca|sm:Q238:it|li:Q347:de|va:Q237:it|fo:Q4628:fo|gi:Q1410:en|im:Q9676:en|je:Q785:en|gg:Q25230:en'.split('|'))}
# Ana sınıflar (adları `fetch` başında Wikidata'dan sorulup denetlenir) → bizdeki tür, en az kaç dilde maddesi olsun.
CLASSES = [
    ('sight', 2, {'Q33506': 'museum', 'Q23413': 'castle', 'Q57831': 'fortress', 'Q16560': 'palace', 'Q839954': 'archaeological site', 'Q4989906': 'monument', 'Q570116': 'tourist attraction', 'Q39715': 'lighthouse', 'Q24354': 'theatre building', 'Q153562': 'opera house', 'Q162875': 'mausoleum', 'Q5003624': 'memorial', 'Q43501': 'zoo', 'Q2281788': 'public aquarium', 'Q2416723': 'theme park', 'Q82117': 'city gate', 'Q6017969': 'scenic viewpoint'}),
    ('park', 2, {'Q34038': 'waterfall', 'Q40080': 'beach', 'Q35509': 'cave', 'Q150784': 'canyon', 'Q167346': 'botanical garden', 'Q46169': 'national park', 'Q130003': 'ski resort'}),
    ('place', 3, {'Q2977': 'cathedral', 'Q32815': 'mosque', 'Q44613': 'monastery', 'Q34627': 'synagogue', 'Q16970': 'church building'}),
    ('sport', 2, {'Q483110': 'stadium', 'Q641226': 'arena'}),
]


def ask(query, tries=5):
    """Resmî sorgu sunucusu, tek kol. "Çok istek" derse söylediği süre kadar beklenir."""
    for t in range(tries):
        try: return json.load(urllib.request.urlopen(urllib.request.Request('https://query.wikidata.org/sparql', urllib.parse.urlencode({'query': query}).encode(), AGENT), timeout=75))['results']['bindings']
        except urllib.error.HTTPError as e: time.sleep(int(e.headers.get('Retry-After') or 60) + 5 if e.code == 429 else 15)
        except Exception: time.sleep(15)
    return None


def families(folder):
    """Her ana sınıfın alt sınıfları: "deniz müzesi" de müzedir. Birden çok ana sınıfa giren alt sınıf ilk yazılana sayılır."""
    path = f'{folder}/siniflar.json'
    if os.path.exists(path): return json.load(open(path))
    roots = {q: n for _, _, group in CLASSES for q, n in group.items()}
    told = {x['i']['value'].rsplit('/', 1)[1]: x['l']['value'] for x in ask(f"SELECT ?i ?l WHERE {{ VALUES ?i {{ {' '.join('wd:' + q for q in roots)} }} ?i rdfs:label ?l. FILTER(LANG(?l) = 'en') }}")}
    if wrong := {q: (n, told.get(q)) for q, n in roots.items() if told.get(q) != n}: raise SystemExit(f'sınıf adı tutmuyor: {wrong}')
    out = {}
    for q in roots:
        got = ask(f'SELECT DISTINCT ?c WHERE {{ ?c wdt:P279* wd:{q}. ?x wdt:P31 ?c. }}'); out[q] = [x['c']['value'].rsplit('/', 1)[1] for x in got or ()]; print(roots[q], len(out[q]), 'alt sınıf', flush=True); time.sleep(2)
    json.dump(out, open(path, 'w')); return out


def fetch(folder, only=()):
    """Önce sınıf sınıf bütün dünyadaki numaralar (hafif sorgular), sonra ülke ülke konum ve adlar."""
    os.makedirs(folder, exist_ok=True); tree = families(folder); path = f'{folder}/numaralar.json'; got = json.load(open(path)) if os.path.exists(path) else {}; own = {q: land for land, (q, _) in LANDS.items()}; q_of = lambda x: x['value'].rsplit('/', 1)[1]
    def items(classes, least):
        rows = ask(f"SELECT DISTINCT ?i ?n ?q WHERE {{ VALUES ?c {{ {' '.join('wd:' + x for x in classes)} }} ?i wdt:P31 ?c; wikibase:sitelinks ?n; wdt:P17 ?q. FILTER(?n >= {least}) }}", 2); time.sleep(1.5)
        if rows is None:
            if len(classes) == 1: print('  olmadı', classes, flush=True); return []
            half = len(classes) // 2; return items(classes[:half], least) + items(classes[half:], least)
        return [(q_of(x['i']), int(x['n']['value']), own[q_of(x['q'])]) for x in rows if q_of(x['q']) in own]
    for kind, least, group in CLASSES:
        for root in group:
            if root in got: continue
            got[root] = [y for at in range(0, len(tree[root]), 40) for y in items(tree[root][at:at + 40], least)]; json.dump(got, open(path, 'w')); print(group[root], len(got[root]), time.strftime('%H:%M'), flush=True)
    lands = defaultdict(dict)
    for kind, least, group in CLASSES:
        for root in group:
            for i, n, land in got[root]: lands[land].setdefault(i, (kind, n))
    for land in only or LANDS:
        out = f'{folder}/{land}-wd.jsonl.gz'
        if os.path.exists(out): continue
        tongues = LANDS[land][1]; langs = ','.join(f"'{x}'" for x in dict.fromkeys([*tongues, 'en', 'tr'])); ids = sorted(lands[land]); where, names, over, lost = {}, defaultdict(dict), set(), 0
        for at in range(0, len(ids), 350):
            some = ' '.join('wd:' + x for x in ids[at:at + 350])
            a = ask(f'SELECT ?i ?la ?lo ?p WHERE {{ VALUES ?i {{ {some} }} ?i p:P625/psv:P625 ?v. ?v wikibase:geoLatitude ?la; wikibase:geoLongitude ?lo; wikibase:geoPrecision ?p. }}')
            b = ask(f'SELECT ?i ?l WHERE {{ VALUES ?i {{ {some} }} ?i rdfs:label ?l. FILTER(LANG(?l) IN ({langs})) }}')
            c = ask(f'SELECT DISTINCT ?i WHERE {{ VALUES ?i {{ {some} }} {{ ?i wdt:P576 ?x }} UNION {{ ?i wdt:P3999 ?x }} UNION {{ ?i wdt:P582 ?x }} UNION {{ ?i wdt:P5816 wd:Q56556915 }} }}')
            if None in (a, b, c): lost += 1; continue
            for x in a:
                p = float(x['p']['value']); i = q_of(x['i'])
                if i not in where or p < where[i][2]: where[i] = round(float(x['la']['value']), 5), round(float(x['lo']['value']), 5), p
            for x in b: names[q_of(x['i'])][x['l']['xml:lang']] = x['l']['value']
            over |= {q_of(x['i']) for x in c}; time.sleep(1)
        if lost: print('yarım kaldı', land, lost, flush=True); continue
        count = Counter()
        with gzip.open(out, 'wt', encoding='utf8', compresslevel=9) as f:
            for i in ids:
                if i not in where or i not in names or i in over: continue
                name = next(names[i][t] for t in [*tongues, 'en', 'tr'] if t in names[i]); kind, n = lands[land][i]; count[kind] += 1
                f.write(json.dumps({'q': i, 'kind': kind, 'title': name, 'also': [x for x in dict.fromkeys(names[i].values()) if x != name], 'lat': where[i][0], 'lon': where[i][1], 'n': n, 'p': round(where[i][2], 6)}, ensure_ascii=False, separators=(',', ':')) + '\n')
        print(land, sum(count.values()), dict(count), time.strftime('%H:%M'), flush=True)


# Kapanış tarihi çoğu kez girilmemiştir ama açıklaması söyler: "former theme park in Ilkeston". Müze gemiler de yer değiştirir. Bunlar haritada yoksa eklenmez.
GONE = re.compile(r"\b(former|formerly|defunct|demolished|closed|destroyed|dismantled|razed|disappeared|vanished|nonexistent|non-existent|no longer|lost|proposed|planned|unbuilt|cancelled|fictional|submerged|relocated|ship|warship|vessel|corvette|frigate|destroyer|cruiser|submarine|u-boat|battleship|aircraft|locomotive|battle|temporary)\b", re.I)
def mark(folder, only=()):
    """İnmiş `<ülke>-wd` listelerinde, açıklaması artık orada olmadığını söyleyen yerlere `o` işareti konur; bakılan dosyanın ilk satırında `seen` alanı kalır."""
    import glob
    for path in sorted(glob.glob(f'{folder}/*-wd.jsonl.gz')):
        rows = [json.loads(l) for l in gzip.open(path, 'rt', encoding='utf8')]; land = os.path.basename(path)[:2]
        if (only and land not in only) or not rows or 'seen' in rows[0]: continue
        old, lost = {}, False
        for at in range(0, len(rows), 350):
            got = ask(f"SELECT ?i ?d WHERE {{ VALUES ?i {{ {' '.join('wd:' + r['q'] for r in rows[at:at + 350])} }} ?i schema:description ?d. FILTER(LANG(?d) = 'en') }}"); time.sleep(1)
            if got is None: lost = True; break
            for x in got:
                if GONE.search(x['d']['value']): old[x['i']['value'].rsplit('/', 1)[1]] = x['d']['value']
        if lost: print('açıklamalar yarım', land, flush=True); continue
        for r in rows:
            if r['q'] in old: r['o'] = 1
        rows[0]['seen'] = 1
        with gzip.open(path + '.new', 'wt', encoding='utf8', compresslevel=9) as f: f.writelines(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n' for r in rows)
        os.replace(path + '.new', path); print(land, len(rows), 'artık yok', len(old), list(old.values())[:3], flush=True)


# Ne olduğunu söyleyen sözcükler: iki yerin yalnız bunları ortaksa aynı yer değildirler.
KINDS = set("""the of de la le les du des di del della dello dei da do dos das el los las and und der die das den y et a an en em im am zu van het i na w u v s st saint san santa sant sankt aziz hagia agios agia
museum musee museo museu muzeum muze muzesi muzej muzeu museet mouseio gallery galerie galeria galerisi castle chateau castello castillo castelo schloss burg zamek hrad kasteel slott kale kalesi hisar hisari kastro fort fortress festung palace palais palazzo palacio palast saray sarayi
monument memorial monumento denkmal aniti anit tower tour torre turm toren kule kulesi lighthouse phare faro leuchtturm feneri fener theatre theater teatro teatr tiyatro tiyatrosu opera house casa maison haus ev evi konak konagi antik kenti kent sehri ancient city site archaeological archeologico oren yeri
waterfall falls cascade cascata wasserfall selale selalesi beach plage playa praia spiaggia strand plaj plaji cave grotte grotta cueva hohle magara magarasi canyon kanyon kanyonu gorge park parc parque parco parki national milli nature garden gardens jardin jardim giardino garten botanical botanik bahcesi zoo aquarium akvaryum
church eglise chiesa iglesia igreja kirche kerk kosciol crkva cathedral cathedrale cattedrale catedral dom katedra mosque cami camii camisi monastery abbey abbaye abbazia kloster klasztor manastir manastiri synagogue sinagog sinagogu basilica basilique stadium stade stadio estadio stadion stadyumu stadi arena
company co inc ltd llc lp corp corporation gmbh sa sas srl spa as ab oy nv bv plc ltda sti limited factory fabrika fabrikasi plant mill works facility terminal station division group industries industrial manufacturing products services usa canada north south east west county tesis tesisi""".split())
SIGHTLY = {'sight', 'park', 'place', 'sport', 'transit', 'school', 'garden', 'library', 'shop', 'food', 'hotel', 'parking'}


def place(folder, box, own, rows, gone, numbered, spotted, fold, say=lambda *_: None):
    """`<ülke>-wd` ve `<ülke>-plant` listelerinden haritada olmayanlar [(tür, ad, enlem, boylam, ün, kent, öteki adlar)] ve var olanların öteki dillerdeki adları {satır: [ad]}.
    numbered: Wikidata numarası → satır (ya da None); spotted: haritada numarası olup yer sayılmayan şeylerin noktası. Kuşkuda kalınca eklenmez: kopya, eksikten kötüdür."""
    import glob; import numpy as np
    w, s, e, n = box; wanted, more, count = [], {}, Counter(); split = lambda name: re.findall(r'[^\W_]+', fold(name).replace("'", ''))
    for path in sorted([*glob.glob(f'{folder}/*-wd.jsonl.gz'), *glob.glob(f'{folder}/*-plant.jsonl.gz')]):
        for r in map(json.loads, gzip.open(path, 'rt', encoding='utf8')):
            q = r.get('q'); r['src'] = 'wd' if q else 'plant'
            if q and q in numbered:
                if numbered[q] is not None: more[numbered[q]] = [fold(x).strip() for x in (r['title'], *r['also'])]
                count['numarası var'] += 1; continue
            if q in spotted: r['lat'], r['lon'], r['p'] = *spotted[q], 0
            if not (w <= r['lon'] <= e and s <= r['lat'] <= n): continue
            if r.get('p', 0) > .0003 or re.fullmatch(r'Q\d+', r['title']): count['konumu kaba'] += 1; continue
            wanted.append(r)
    if own and wanted: wanted = [r for r, k in zip(wanted, own(np.array([r['lat'] for r in wanted]), np.array([r['lon'] for r in wanted]))) if k]
    if not wanted: say('gezi yerleri', dict(count)); return [], more
    # Haritadaki yerlerden yalnız adayların çevresindekiler tutulur.
    cell = lambda la, lo: (int(la * 60), int(lo * 60 * math.cos(math.radians(round(la))))); around = {}
    for r in wanted:
        a, b = cell(r['lat'], r['lon'])
        for i in (a - 1, a, a + 1):
            for j in (b - 1, b, b + 1): around.setdefault((i, j), [])
    for i, r in enumerate(rows):
        if r[0] not in ('street', 'town') and i not in gone and (box_ := around.get(cell(r[4], r[5]))) is not None: box_.append((i, r[0], r[4], r[5], [frozenset(split(x)) for x in dict.fromkeys([r[1], *r[7].split('|')]) if x], ''.join(split(r[1]))))
    fresh = []
    for r in sorted(wanted, key=lambda r: -r.get('n', 0)):
        la, lo, plant = r['lat'], r['lon'], r['src'] == 'plant'; a, b = cell(la, lo); k = math.cos(math.radians(la)); reach = 800 if plant else 2500 if r['kind'] == 'park' else 1200; near = []
        for x in (x for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for x in around.get((i, j), ())):
            d = math.hypot(la - x[2], (lo - x[3]) * k) * 111195
            if d < reach: near.append((d, x))
        told = Counter(t for _, x in near for t in frozenset().union(*x[4])); names = [frozenset(split(x)) for x in dict.fromkeys([r['title'], *r['also']] if 'also' in r else [r['title']])]; tights = {''.join(split(x)) for x in [r['title'], *r.get('also', ())]}
        weight = lambda t: (.3 if t in KINDS else 1) / max(1, told[t]) ** .5
        def same(d, x):
            if any(len(t) > 5 and len(x[5]) > 5 and (t in x[5] or x[5] in t) for t in tights): return True
            for mine in names:
                all_ = sum(map(weight, mine)) or 1
                for other in x[4]:
                    both = mine & other
                    if not both - KINDS: continue
                    if sum(map(weight, both)) / all_ >= .5 and (d < reach / 2 or len(both) > 1): return True
                    if d < (400 if plant else 300) and (plant or x[1] in SIGHTLY) and any(len(t) > 3 and told[t] < 8 for t in both - KINDS): return True
            return False
        hit = next((x for d, x in sorted(near, key=lambda e: e[0]) if same(d, x)), None)
        if hit:
            count[r['src'] + ' zaten var'] += 1
            if not plant and hit[0] < len(rows) and hit[1] in SIGHTLY and hit[0] not in more: more[hit[0]] = [fold(x).strip() for x in r['also']]
            continue
        if r.get('o'): count['artık yok'] += 1; continue
        level = 0 if plant else min(3, round(math.log2(1 + r['n']))); fresh.append((r['kind'], r['title'], la, lo, level, r.get('town', ''), [fold(x).strip() for x in r.get('also', ())])); count[r['src'] + ' eklenen'] += 1
        around[a, b].append((len(rows) + len(fresh), r['kind'], la, lo, names, ''.join(split(r['title']))))
    say('gezi yerleri ve tesisler', len(wanted), dict(count))
    if path := os.environ.get('SIGHTS_LOG'):
        with open(path, 'w', encoding='utf8') as f:
            for x in fresh: print(x[0], x[1], x[4], x[2], x[3], '; '.join(x[6][:3]), sep='\t', file=f)
    return fresh, more


if __name__ == '__main__':
    if sys.argv[1] == 'fetch': fetch(sys.argv[2], sys.argv[3:])
    if sys.argv[1] == 'mark': mark(sys.argv[2], sys.argv[3:])
