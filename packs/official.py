"""Devletlerin açık lisansla yayımladığı bütün ülkeyi kapsayan yer listeleri; listed.py'nin okuduğu satırlara çevrilir.

    python3 -I official.py <kaynak> <klasör>      → <klasör>/<ülke>-<kaynak>.jsonl.gz
    python3 -I official.py list                   → kaynakların adları

gb-food      İngiltere, Galler, İskoçya, Kuzey İrlanda: gıda denetimi görmüş işyerleri (Food Standards Agency, OGL v3.0)
us-bank      ABD: mevduat sigortası olan bankaların bütün şubeleri ve son yıllardaki birleşmeler (FDIC, kamu malı)
us-store     ABD: gıda yardımı kabul eden marketler (USDA SNAP, kamu malı)
us-charge    ABD ve Kanada: herkese açık şarj istasyonları (ABD Enerji Bakanlığı AFDC, kamu malı); ca-charge aynı çağrıdan yazılır
de-charge    Almanya: şarj noktaları kütüğü (Bundesnetzagentur.de, CC BY 4.0)
fr-charge    Fransa: şarj noktalarının birleşik kütüğü (data.gouv.fr IRVE, Licence Ouverte 2.0)
fr-sirene    Fransa: tabelası olan işyerleri (INSEE Sirene ve yer verisi, Licence Ouverte 2.0)
no-register  Norveç: çalışanı olan işyerleri (Brønnøysundregistrene, NLOD 2.0), yerleri resmî adres verisinden (Kartverket, CC BY 4.0)
gb-care      İngiltere: hastane, muayenehane, bakımevi (Care Quality Commission, OGL v3.0)
es-madrid    Madrid: açık dükkânların günlük sayımı (Ayuntamiento de Madrid, CC BY 4.0)
us-chicago   Chicago: geçerli işyeri ruhsatları (City of Chicago Data Portal)
us-food      New York eyaleti ve kenti: denetlenen lokantalar (health.data.ny.gov, NYC Open Data)
nl-charge    Hollanda: herkese açık şarj noktaları (NDW, CC0)
ocm-charge   kendi kütüğü olmayan ülkeler: şarj istasyonları (Open Charge Map, CC BY 4.0; aktardığı devlet ve işletmeci listeleriyle)
us-plant     ABD: sanayi tesisleri (EPA Toxics Release Inventory), yakıt ve tren–tır aktarma terminalleri, tır parkları, feribot iskeleleri (BTS NTAD); kamu malı
ca-plant     Kanada: sanayi tesisleri (Environment and Climate Change Canada, NPRI; Open Government Licence – Canada)
us-school    ABD: devlet okulları, özel okullar, kolej ve üniversiteler (NCES EDGE, kamu malı)
us-library   ABD: halk kütüphaneleri ve şubeleri (IMLS Public Libraries Survey, kamu malı)
fr-public    Fransa: eczane, hastane, laboratuvar, sağlık merkezi, huzurevi (FINESS) ve okullar (Annuaire de l'éducation); Licence Ouverte 2.0
ca-public    Kanada: okullar, hastane ve klinikler, kütüphane ve müzeler (Statistics Canada ODEF, ODHF, ODCAF; Open Government Licence – Canada)
atp          bütün ülkeler: altı bin zincirin kendi sitelerindeki şube listeleri (AllThePlaces, CC0); her ülke için bir dosya
"""
import csv, difflib, gzip, io, json, math, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

AGENT = {'User-Agent': 'map-pack-builder/1.0'}
csv.field_size_limit(1 << 24)


def get(url, headers=None, tries=5):
    for t in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers={**AGENT, **(headers or {})}), timeout=180).read()
        except Exception as e:
            if t == tries - 1: raise
            print('yeniden', url[:90], str(e)[:60], file=sys.stderr); time.sleep(8 * (t + 1))


def fold(s):
    s = unicodedata.normalize('NFKD', (s or '').replace('ı', 'i').replace('ß', 'ss').lower()); return re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in s if not unicodedata.combining(c))).strip()


SMALL = {'of', 'and', 'the', 'at', 'in', 'on', 'for', 'to', 'by', 'de', 'la', 'le', 'du', 'des', 'der', 'die', 'das', 'und', 'an', 'am', 'im', 'y', 'n'}
def title(name):
    """TÜMÜ BÜYÜK ya da tümü küçük yazılmış ad okunur yazıma çevrilir; kısaltmalar (BP, KFC, 7-ELEVEN'ın 7'si) kalır."""
    letters = [c for c in name if c.isalpha()]
    if len(letters) < 4 or not (all(c.isupper() for c in letters) or all(c.islower() for c in letters)): return name
    out = []
    for i, w in enumerate(name.split()):
        low = w.lower(); bare = re.sub(r'[^a-z]', '', low)
        if i and low in SMALL: out.append(low)
        elif 1 < len(bare) <= 3 and not re.search('[aeiouy]', bare): out.append(w.upper())
        else: out.append(re.sub(r"(^|[-/(&.])([^\W\d_])", lambda m: m[1] + m[2].upper(), low))
    return ' '.join(out)


TRADING = re.compile(r'^.*\b(?:t/as?|t\.a\.?|trading as|dba|d/b/a)\b[\s:.-]*', re.I)
LEGAL = re.compile(r'[\s,.-]+(?:ltd|limited|llp|plc|l\.?l\.?c|inc|incorporated|corp|corporation|co|lp|gmbh|gmbh & co\.? kg|ag|kg|e\.?k|ohg|mbh|sas|sarl)\.?$', re.I)
def sign(name):
    """Kayıttaki unvandan tabeladaki ad: "ABC FOODS LTD T/A MARIO'S" → "Mario's"."""
    name = re.sub(r'\s+', ' ', (name or '').replace('`', "'").replace('’', "'")).strip(' "\'.,-*'); short = TRADING.sub('', name).strip(' "\'.,-')
    if len(short) > 2: name = short
    for _ in range(3): name = LEGAL.sub('', name).strip(' ,.-')
    name = re.sub(r'\s*\((?:[^()]{0,60})\)?$', '', name) if len(re.sub(r'\s*\(.*', '', name)) > 3 else name
    return title(name.strip(' ,.-'))


# Kayıtta şirket diliyle yazılan büyük zincirlerin tabelası.
SIGNS = {c: [(re.compile(a, re.I), b) for a, b in rules] for c, rules in {
    'gb': [(r'^tesco stores?( ltd)?$', 'Tesco'), (r'^aldi( stores?)?( uk)?$', 'Aldi'), (r'^lidl( (uk|gb|great britain).*)?$', 'Lidl'), (r'^asda( stores?)?$', 'Asda'), (r"^sainsbury'?s( supermarkets?)?$", "Sainsbury's"), (r"^sainsbury'?s local$", "Sainsbury's Local"), (r'^(wm )?morrisons?( supermarkets?)?$', 'Morrisons'),
           (r'^iceland( (frozen )?foods?)?$', 'Iceland'), (r"^mc ?donald'?s( restaurants?)?( ltd)?$", "McDonald's"), (r'^boots( uk| the chemists?)?$', 'Boots'), (r'^superdrug( stores?)?$', 'Superdrug'), (r'^w ?h ?smith', 'WHSmith'), (r'^one stop( stores?)?$', 'One Stop'), (r'^starbucks( coffee( company)?)?$', 'Starbucks'), (r'^costa( coffee)?$', 'Costa Coffee'),
           (r"^domino'?s( pizza)?$", "Domino's Pizza"), (r"^papa john'?s( pizza)?$", "Papa Johns"), (r'^b ?(&|and) ?m( retail| bargains| home ?stores?| stores?)?$', 'B&M'), (r'^premier( stores?)?$', 'Premier'), (r"^nando'?s$", "Nando's"), (r'^holland (&|and) barrett$', 'Holland & Barrett'), (r'^marks (&|and) spencer( simply foods?)?$', 'M&S'), (r'^(the )?(midcounties |southern |central england |east of england |lincolnshire |heart of england )?co-?op(erative)?( group)?( food(store)?| foods?)?( stores?| ltd)?$', 'Co-op Food'), (r'^kfc|^kentucky fried chicken', 'KFC')],
    'us': [(r'^dollar ?tree$', 'Dollar Tree'), (r'^wal-?mart (sc|s/c|super ?center)$', 'Walmart Supercenter'), (r'^wal-?mart$', 'Walmart'), (r"^casey'?s( general( stores?)?)?$", "Casey's"), (r'^cvs( ?/? ?pharmacy)?$', 'CVS Pharmacy'), (r'^7-? ?eleven.*', '7-Eleven'), (r'^publix( super markets?)?$', 'Publix'), (r'^walgreens?( co)?$', 'Walgreens'), (r'^race ?trac$', 'RaceTrac'), (r'^quik ?trip$', 'QuikTrip'),
           (r'^target( stores?)?( t)?$', 'Target'), (r'^heb$', 'H-E-B'), (r'^arco ampm$', 'ARCO ampm'), (r'^turkey hill.*', 'Turkey Hill'), (r'^weis markets?$', 'Weis Markets'), (r'^ingles markets?$', 'Ingles Markets'), (r'^jewel( food| osco)?.*', 'Jewel-Osco')]}.items()}
def shown(name, country): return next((b for a, b in SIGNS[country] if a.search(name)), name)


def write(folder, name, rows, heads=()):
    os.makedirs(folder, exist_ok=True); path = f'{folder}/{name}.jsonl.gz'; count = Counter(r['kind'] for r in rows)
    with gzip.open(path, 'wt', encoding='utf8', compresslevel=9) as f:
        for r in [*heads, *rows]: f.write(json.dumps({k: v for k, v in r.items() if v not in (None, '', [])}, ensure_ascii=False, separators=(',', ':')) + '\n')
    print(name, len(rows), 'yer', dict(count.most_common()), os.path.getsize(path) >> 10, 'KB', flush=True)


def spot(la, lo):
    try: la, lo = round(float(str(la).replace(',', '.')), 5), round(float(str(lo).replace(',', '.')), 5)
    except (TypeError, ValueError): return None
    return (la, lo) if abs(la) > 1 and -180 <= lo <= 180 and 15 < la < 84 else None


# ---------------------------------------------------------------- Birleşik Krallık
COFFEE = re.compile(r"\b(coffee|cafe|café|caffe|espresso|starbucks|costa|caffè|tea ?rooms?|tearooms?|latte|roasters?|barista|nero)\b", re.I)
RETAIL = [('pharmacy', re.compile(r"\b(pharmacy|chemists?|boots)\b", re.I)), ('fuel', re.compile(r"\b(petrol|service station|filling station|garage|shell|esso|texaco|bp|jet|gulf|murco)\b", re.I)), ('post', re.compile(r"\bpost office\b", re.I)),
          ('groceries', re.compile(r"\b(stores?|newsagents?|news|convenience|foods?|mini ?markets?|mini ?mart|mart|supermarket|express|off ?licen[cs]e|wines?|booze|butchers?|meats?|bakers?|bakery|bakehouse|patisserie|greengrocers?|fruits?|veg|fishmongers?|deli|delicatessen|farm shop|grocer(?:s|y|ies)?|local|premier|spar|londis|nisa|costcutter|co-?op|bargain booze|halal|asian|polish|polski|sklep)\b", re.I))]
CARE = [('school', re.compile(r"\b(nursery|nurseries|pre-?school|playgroup|day ?care|kindergarten|montessori|after ?school|children'?s centre|kids ?club|wraparound)\b", re.I)), ('health', re.compile(r"\b(hospital|hospice|infirmary|surgery|clinic|care home|nursing home|rest home|care centre|medical|health centre|residential|nursing)\b", re.I))]
CATERER = re.compile(r'\b(mediclean|sodexo|compass group|aramark|chartwells|baxter ?storey|elior|caterlink|iss (uk|facility|mediclean)|mitie|eurest|medirest|bidfood|brakes|taylor shaw|harrison catering|aspens|dolce)\b', re.I)
def gb_food(folder):
    head = {'x-api-version': '2', 'accept': 'application/json'}; import xml.etree.ElementTree as ET
    files = [a['FileName'] for a in json.loads(get('https://api.ratings.food.gov.uk/Authorities', head))['authorities']]; seen, rows, drop = set(), [], Counter()
    def one(url):
        out = []
        for e in ET.fromstring(get(url.replace('http://', 'https://'))).iter('EstablishmentDetail'):
            t = e.findtext; g = e.find('Geocode'); at = spot(g.findtext('Latitude'), g.findtext('Longitude')) if g is not None else None
            if at: out.append((t('FHRSID'), t('BusinessName'), t('BusinessTypeID'), ', '.join(filter(None, (t(f'AddressLine{i}') for i in (1, 2, 3, 4)))), t('PostCode') or '', at))
            else: drop['konumu yok'] += 1
        return out
    with ThreadPoolExecutor(4) as pool: batches = list(pool.map(one, files))
    for batch in batches:
        for ident, name, kind_id, address, post, (la, lo) in batch:
            name = shown(sign(name), 'gb'); kind = None
            if ident in seen or len(name) < 2 or not set(fold(name).split()) - GENERIC or CATERER.search(name): continue
            seen.add(ident)
            if kind_id in ('1', '7844'): kind = 'coffee' if COFFEE.search(name) else 'food'
            elif kind_id == '7843': kind = 'food'
            elif kind_id == '7842': kind = 'hotel'
            elif kind_id == '7840': kind = 'groceries'
            elif kind_id == '4613': kind = next((k for k, r in RETAIL if r.search(name)), 'shop')
            elif kind_id == '7845': kind = 'school' if CARE[0][1].search(name) else None  # okulların kendisi haritada var; burada yazan çoğu kez okulun yemekçisidir
            elif kind_id == '5': kind = next((k for k, r in CARE if r.search(name)), None)  # evinde çocuk bakanlar alınmaz
            if not kind or re.search(r'child ?mind|\bcatering\b|\bmobile\b|\bvan\b|\bstall\b|\bkiosk\b|\bvending\b|\bc/o\b|\bat home\b', name, re.I): drop['tür dışı'] += 1; continue
            rows.append(dict(name=name, kind=kind, lat=la, lon=lo, address=address, town=''))
    print(len(files), 'belediye', dict(drop)); write(folder, 'gb-food', rows)


# ---------------------------------------------------------------- ABD
BANKS = {'jpmorgan chase bank': 'Chase Bank', 'truist bank': 'Truist', 'the huntington national bank': 'Huntington Bank', 'manufacturers and traders trust company': 'M&T Bank', 'wells fargo bank': 'Wells Fargo', 'citibank': 'Citibank', 'keybank': 'KeyBank', 'u s bank': 'U.S. Bank', 'fifth third bank': 'Fifth Third Bank', 'bmo bank': 'BMO',
         'first citizens bank trust company': 'First Citizens Bank', 'capital one': 'Capital One', 'zions bancorporation': 'Zions Bank', 'the bank of new york mellon': 'BNY', 'american express national bank': 'American Express'}
NA = re.compile(r',?\s*(?:national association|n\.?\s?a\.?|national banking association|f\.?s\.?b\.?|ssb|state savings bank|federal savings bank|inc\.?)$', re.I)
def bank(name):
    name = re.sub(r'\s+', ' ', name or '').strip()
    for _ in range(2): name = NA.sub('', name).strip(' ,')
    name = re.sub(r'^The (?=.{8})', '', BANKS.get(fold(name), name)); return re.sub(r'(?<=Trust) Company,? of \w+$', '', name)
def us_bank(folder):
    api = 'https://api.fdic.gov/banks/'; out, rows, heads = [], [], defaultdict(set); at = 0
    while True:
        page = json.loads(get(f'{api}locations?fields=NAME,OFFNAME,ADDRESS,CITY,STALP,LATITUDE,LONGITUDE,SERVTYPE,CERT&sort_by=ID&limit=10000&offset={at}&format=json')); out += [d['data'] for d in page['data']]; at += 10000
        if at >= page['meta']['total']: break
    past = [d['data'] for y in range(2019, 2028) for d in json.loads(get(f'{api}history?filters=' + urllib.parse.quote(f'CHANGECODE:[220 TO 229] AND EFFDATE:[{y}-01-01 TO {y}-12-31]') + '&fields=OUT_INSTNAME,SUR_INSTNAME,ACQ_INSTNAME,SUR_CERT,ACQ_CERT,EFFDATE&limit=10000&format=json'))['data']]
    now = {}
    for d in out: now[str(d['CERT'])] = bank(d['NAME'])
    old = defaultdict(set); heir = {}
    for d in sorted(past, key=lambda d: d['EFFDATE']):
        cert = d.get('ACQ_CERT') or d.get('SUR_CERT'); before = bank(d.get('OUT_INSTNAME'))
        if before and cert: heir[before] = str(cert)
    alive = set(now.values())
    for before, cert in heir.items():
        if cert in now and before not in alive and fold(before) != fold(now[cert]): old[now[cert]].add(before)
    for d in out:
        p = spot(d.get('LATITUDE'), d.get('LONGITUDE')); name = now[str(d['CERT'])]
        if not p or d.get('SERVTYPE') in (13, 21, 22, 27, 28, 29, 30): continue  # yalnız internet, gezici ya da kapalı alan
        heads[name].add(name); rows.append(dict(name=name, kind='bank', lat=p[0], lon=p[1], address=title(d.get('ADDRESS') or ''), town=title(d.get('CITY') or ''), brand=name))
    def forms(name):
        f = fold(name); all_ = {f, re.sub(r' (bank|bank trust|bank and trust|trust company|bank trust company)$', '', f), re.sub(r'^the ', '', f)}; return sorted(x for x in all_ if len(x) > 3)
    write(folder, 'us-bank', rows, [dict(brand=n, whole=True, forms=forms(n), old=sorted(old.get(n, ()))) for n in sorted(heads)])


TRADE = re.compile(r"\b(markets?|marts?|stores?|grocer(?:y|ies|s)?|deli|delicatessen|foods?|bodega|convenience|liquors?|bakery|meats?|carniceria|farms?|shops?|supermarkets?|supermercado|superette|pharmacy|drugs?|express|fruits?|produce|seafood|fish|butcher|panaderia|tienda|mercado|corner|pantry|variety|minimart|provisions?|co-?op|halal|station|gas|fuel|travel|plaza|quick|quik|stop|kwik|general)\b", re.I)
FIRM = re.compile(r'\b(enterprises?|holdings?|petroleum|management|propert(?:y|ies)|associates|partners|group|ventures?|investments?|industries|brothers|sons|trading|distribut\w+|oil)\b', re.I)
def us_store(folder):
    api = 'https://services1.arcgis.com/RLQu0rK7h4kbsBq5/arcgis/rest/services/snap_retailer_location_data/FeatureServer/0/query?'; total = json.loads(get(api + 'where=1%3D1&returnCountOnly=true&f=json'))['count']; raw = []
    def page(at): return [f['attributes'] for f in json.loads(get(api + urllib.parse.urlencode({'where': '1=1', 'outFields': 'Store_Name,Store_Type,Store_Street_Address,City,State,Latitude,Longitude', 'orderByFields': 'ObjectId', 'resultOffset': at, 'resultRecordCount': 1000, 'returnGeometry': 'false', 'f': 'json'})))['features']]
    with ThreadPoolExecutor(4) as pool:
        for part in pool.map(page, range(0, total, 1000)): raw += part
    if len(raw) < total * .99: raise SystemExit(f'eksik geldi: {len(raw)}/{total}')
    # Zincirlerin adı sonunda şube numarasıyla yazılır: "Walgreens 3211", "7-Eleven 37528B".
    bare = lambda n: re.sub(r'\s+(?:store\s*)?(?:no\.?|#)?\s*[a-z]{0,2}\d{2,}[a-z]?$|\s*#\s*\w*\d\w*$|\s+NO$', '', n.strip(), flags=re.I).strip(' #-'); often = Counter(fold(bare(r['Store_Name'] or '')) for r in raw); rows, drop = [], Counter()
    for r in raw:
        p = spot(r['Latitude'], r['Longitude']); name = bare(r['Store_Name'] or ''); chain = often[fold(name)] >= 20
        if not p or len(name) < 3: continue
        name = shown(sign(name), 'us')
        if r['Store_Type'] in ('Farmers and Markets', 'Other') and not chain: drop['pazar ve ötekiler'] += 1; continue
        if FIRM.search(name) and not TRADE.search(name): drop['yalnız şirket unvanı'] += 1; continue
        if not chain and not TRADE.search(name) and r['Store_Type'] != 'Restaurant Meals Program': drop['yalnız şirket unvanı'] += 1; continue
        kind = ('coffee' if COFFEE.search(name) else 'food') if r['Store_Type'] == 'Restaurant Meals Program' else 'pharmacy' if re.search(r'pharmac|walgreens|cvs|rite aid|duane reade', name, re.I) else 'fuel' if re.search(r'\b(gas|fuel|shell|exxon|chevron|mobil|sunoco|citgo|texaco|valero|marathon|conoco|sinclair|bp)\b', name, re.I) else 'shop' if r['Store_Type'] == 'Other' else 'groceries'
        rows.append(dict(name=name, kind=kind, lat=p[0], lon=p[1], address=title(r['Store_Street_Address'] or ''), town=title(r['City'] or '')))
    print(total, 'kayıt', dict(drop)); write(folder, 'us-store', rows)


def sites(points, reach=70):
    """Aynı işletmecinin yan yana duran şarj noktaları tek yerdir: [(ad, enlem, boylam, adres, kent)] → sayılarıyla birlikte teke inmişi."""
    grid, out = defaultdict(list), []
    for name, la, lo, address, town in points:
        k = math.cos(math.radians(la)); a, b = int(la * 1000), int(lo * 700); key = fold(name)
        same = next((s for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for s in grid[i, j] if s[0] == key and math.hypot(s[1] - la, (s[2] - lo) * k) * 111195 < reach), None)
        if same: same[5] += 1; continue
        s = [key, la, lo, name, (address, town), 1]; grid[a, b].append(s); out.append(s)
    return [(s[3], s[1], s[2], *s[4], s[5]) for s in out]


NETWORKS = {'chargepoint network': 'ChargePoint', 'tesla': 'Tesla Supercharger', 'tesla destination': 'Tesla Destination Charger', 'blink network': 'Blink', 'evgo network': 'EVgo', 'electrify america': 'Electrify America', 'electrify canada': 'Electrify Canada', 'flo': 'FLO', 'shell recharge': 'Shell Recharge', 'evconnect': 'EV Connect', 'ev connect': 'EV Connect',
            'semacharge network': 'SemaConnect', 'opcharge': 'OpConnect', 'opconnect': 'OpConnect', 'non networked': '', 'other': '', 'circuit electrique': 'Circuit électrique', 'evcs': 'EVCS', 'rivian adventure': 'Rivian Adventure Network', 'rivian waypoints': 'Rivian Waypoints', 'bchydro': 'BC Hydro EV', 'ivy': 'Ivy Charging Network', 'chargelab': 'ChargeLab', 'chargesmart ev': 'ChargeSmart EV', 'ampup': 'AmpUp', 'evrange': 'EV Range'}
def us_charge(folder):
    raw = list(csv.DictReader(io.StringIO(get('https://developer.nlr.gov/api/alt-fuel-stations/v1.csv?api_key=DEMO_KEY&fuel_type=ELEC&status=E&access=public&country=all').decode('utf8', 'replace')))); by = defaultdict(list)
    for r in raw:
        p = spot(r['Latitude'], r['Longitude']); net = (r.get('EV Network') or '').strip(); shown = NETWORKS.get(fold(net), re.sub(r'(?i)\s+network$', '', net)); station = sign(r['Station Name'])
        if not p: continue
        name = shown or re.sub(r'(?i)\s*-?\s*(tesla destination|ev charg\w*.*|charging station.*)$', '', station).strip()
        if not name: continue
        if not re.search(r'charg|supercharg|electri|recharge|\bev\b', name, re.I): name += ' EV Charging'
        by['ca' if r.get('Country') == 'CA' else 'us'].append((name, *p, title(r['Street Address'] or ''), title(r['City'] or '')))
    for country, points in by.items(): write(folder, f'{country}-charge', [dict(name=n, kind='charge', lat=la, lon=lo, address=a, town=t) for n, la, lo, a, t, _ in sites(points)])


# ---------------------------------------------------------------- Almanya, Fransa
PLUGWORD = re.compile(r'lade|charg|e-?mobil|recharge|\bev\b|elektro|ionity|tesla|enbw|fastned|allego|aral pulse', re.I)
def de_charge(folder):
    page = get('https://www.bundesnetzagentur.de/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/start.html').decode('utf8', 'replace'); url = sorted(set(re.findall(r'https://data\.bundesnetzagentur\.de/[^"]+Ladesaeulenregister[^"]+\.csv', page)))[-1]
    data = get(url); text = data.decode('utf-8-sig') if data[:3] == b'\xef\xbb\xbf' else data.decode('cp1252', 'replace') if b'\xc3' not in data[:200000] else data.decode('utf8', 'replace'); lines = text.splitlines(); top = next(i for i, l in enumerate(lines) if 'Breitengrad' in l and 'Betreiber' in l); points = []
    for r in csv.DictReader(lines[top:], delimiter=';'):
        r = {(k or '').strip(): (v or '').strip() for k, v in r.items() if isinstance(v, str) or v is None}; p = spot(r.get('Breitengrad'), r.get('Längengrad'))
        if not p or (r.get('Status') and 'Betrieb' not in r['Status']): continue
        name = sign(r.get('Anzeigename (Karte)') or r.get('Betreiber') or '')
        if len(name) < 2: continue
        points.append((name if PLUGWORD.search(name) else f'{name} Ladestation', *p, f"{r.get('Straße', '')} {r.get('Hausnummer', '')}".strip(), r.get('Ort', '')))
    print(url.rsplit('/', 1)[-1], len(points), 'nokta'); write(folder, 'de-charge', [dict(name=n, kind='charge', lat=la, lon=lo, address=a, town=t) for n, la, lo, a, t, _ in sites(points)])


def fr_charge(folder):
    meta = json.loads(get('https://www.data.gouv.fr/api/1/datasets/fichier-consolide-des-bornes-de-recharge-pour-vehicules-electriques/')); url = next(r['url'] for r in meta['resources'] if r['format'] == 'csv' and 'onsolidation' in r['title'] and 'ocumentation' not in r['title']); points, seen = [], set()
    for r in csv.DictReader(io.StringIO(get(url).decode('utf8', 'replace'))):
        if (r.get('id_station_itinerance') or r.get('id_station_local')) in seen: continue
        seen.add(r.get('id_station_itinerance') or r.get('id_station_local')); p = spot(r.get('consolidated_latitude'), r.get('consolidated_longitude'))
        if not p or (r.get('condition_acces') or '').startswith('Accès réservé'): continue
        name = sign(r.get('nom_enseigne') or r.get('nom_operateur') or '')
        if len(name) < 2: continue
        points.append((name if PLUGWORD.search(name) else f'{name} Recharge', *p, title(re.sub(r',?\s*\d{5}.*$', '', r.get('adresse_station') or '')), r.get('consolidated_commune') or ''))
    print(len(points), 'istasyon'); write(folder, 'fr-charge', [dict(name=n, kind='charge', lat=la, lon=lo, address=a, town=t) for n, la, lo, a, t, _ in sites(points)])


# ---------------------------------------------------------------- haritaya katmak (places.py çağırır)
CHARGER = re.compile(r'sarj|charg|lade|laad|ladd|recharge|\bbornes?\b|\bev\b|tesla|ionity|fastned|allego|enbw|electri|elektro|izivia|driveco|reveo|freshmile|mobilize|aral pulse|power ?dot|carga|\bblink\b|\bflo\b|evgo|semaconnect|opconnect|swtch|shell recharge')
NETS = re.compile(r'\b(tesla|ionity|fastned|allego|enbw|electrify|evgo|chargepoint|blink|flo|izivia|driveco|electra|aral pulse|shell recharge|totalenergies|evcs|rivian|circuit electrique|lidl|aldi|ewe go|mer|e on|power ?dot)\b')
FAMILY = {k: f for f, names in dict(eat='food coffee', buy='groceries shop fuel pharmacy hardware garden', plug='charge', care='health', stay='hotel food', learn='school', cash='bank', mail='post').items() for k in names.split()} | {'food': 'eat', 'hotel': 'stay'}
metres = lambda a, b, c, d: math.hypot(a - c, (b - d) * math.cos(math.radians(a))) * 111195


GENERIC = set('the and of at in on by to a an de la le les el los du des der die das und et y cafe caffe coffee restaurant ristorante restaurante bar pub grill kitchen pizza pizzeria kebab kebabs fish chips chip fried chicken burger burgers shop shops takeaway bakery bakers store stores market markets '
              'mini food foods mart supermarket convenience express deli news newsagent newsagents pharmacy chemist hotel inn guest house nursery school care home homes centre center co company inc llc ltd limited corp station gas fuel service services local general grocery wine wines liquor liquors spirits beer smoke tobacco off licence plus super '
              'bazar alimentacion frutas verduras fruteria pescaderia polleria papeleria libreria ferreteria merceria zapateria lavanderia tintoreria joyeria estanco loteria inmobiliaria gestoria asesoria asesores abogados gimnasio kiosco quiosco prensa ropa moda muebles informatica reparacion reparaciones calzado una estetica belleza centro clinica dental academia autoescuela guarderia taller talleres despacho estudio oficina local tapas cerveceria cafeteria meson bodega '
              'aux au chez brasserie boulangerie patisserie boucherie charcuterie epicerie supermarche hypermarche pharmacie garage salon coiffure coiffeur institut beaute tabac presse ecole elementaire primaire publique prive privee bilingue cabinet agence residence camping gite '
              'backerei metzgerei apotheke gasthaus gasthof gaststatte schule grundschule kindergarten filiale friseur farmacia tabacchi tabaccheria trattoria osteria albergo scuola panificio macelleria parrucchiere panaderia carniceria peluqueria tienda escuela colegio hostal '
              'bakkerij slagerij kapper apotheek basisschool avd avdeling skole barnehage butikk frisor apotek apteka sklep szkola restauracja piekarnia market eczane eczanesi restoran lokantasi'.split())


# Okul adlarının kısaltmaları ve bir yerde tek olan kurumların adları: "Hope Valley El. School" ile "Hope Valley Elementary School", "City Fire Dept" ile "Fire Station 31" aynı yerdir.
SHORT = {'hs': 'high school', 'ms': 'middle school', 'es': 'elementary school', 'el': 'elementary', 'elem': 'elementary', 'sr': 'senior', 'jr': 'junior', 'sch': 'school', 'schl': 'school', 'tech': 'technical', 'ctr': 'center', 'cntr': 'center', 'acad': 'academy'}
SOLE = [re.compile(p) for p in (r' (fire|bomberos?|pompiers?|feuerwehr|brandweer|itfaiye\w*|vigili) ', r' (police|sheriff|gendarmerie|polizei\w*|politie|policia|polizia|carabinieri|emniyet|karakol\w*) ', r' (library|librarie|bibliothe\w*|biblioteca|biblioteka|knjiznica|kutuphane\w*|kirjasto\w*) ', r' (town hall|city hall|mairie|hotel de ville|rathaus|gemeentehuis|stadhuis|municipio|ayuntamiento|kommunehus\w*|radhus\w*) ', r' (courthouse|tribunal|adliye\w*) ')]


def alike(a, b, least):
    m = difflib.SequenceMatcher(None, a, b); return m.real_quick_ratio() > least and m.quick_ratio() > least and m.ratio() > least


def place(folder, box, own, rows, gone, have, judge, doors_of, first, fold, say=lambda *_: None):
    """Listelerdeki yerlerden haritada olmayanlar [(tür, ad, sokak, numara, enlem, boylam, ün, kent, öteki adlar)] ve adı değişmiş olanlar {satır: yeni ad}.
    rows: haritadaki bütün yerler (places.py'nin satırları); have: overture.Known; judge: overture.Doors; doors_of({(sokak, numara)}): o kapıların yerleri; first: numara sokağın önünde mi yazılır."""
    import glob, plug; import numpy as np
    w, s, e, n = box; fresh, renamed, log = [], {}, []; grid = defaultdict(list); told = Counter()
    split = lambda name: [t[:-1] if len(t) > 3 and t[-1] == 's' else t for t in re.findall(r'[^\W_]+', fold(name).replace("'", ''))]; plain = lambda name: ' '.join(split(name))
    def core(name): t = split(name); return frozenset(x for x in t if x not in GENERIC) or frozenset(t)
    # Kareler 74 metredir (bölgenin en kuzeyinde bile): dükkânların büyük çoğunluğu için yalnız dibine bakılır, kent merkezinde iki sokak ötesi binlerce yer eder.
    slim = 1500 * math.cos(math.radians(min(80, max(abs(s), abs(n))))); wide, sought = {}, set()
    def put(i, kind, name, also, la, lo):
        c = core(name); told.update(c); x = (i, kind, la, lo, c, f' {plain(name)} {plain(also)} ', ''.join(split(name))); grid[int(la * 1500), int(lo * slim)].append(x)
        if kind in ('fuel', 'bank', 'charge'): grid[kind, int(la * 200), int(lo * slim / 7.5)].append(x)
        spread(x)
    def spread(x):
        """Zincir adlarında geçen sözcükler: şubeyi 500 metre içinde ararken bütün yerlere bakılmaz."""
        for t in sought.intersection(x[5].split()): wide.setdefault((t, int(x[2] * 200), int(x[3] * slim / 7.5)), []).append(x)
    for i, r in enumerate(rows):
        if r[0] in FAMILY and i not in gone: put(i, r[0], r[1], r[7], r[4], r[5])
    often = max(12, len(rows) // 2500)
    alone = defaultdict(list)  # adın ayırt eden sözcükleri → aynı adlı yerler
    for i, r in enumerate(rows):
        if r[0] in FAMILY and i not in gone and not (c := core(r[1])) <= GENERIC: alone[c, FAMILY[r[0]]].append((r[4], r[5]))
    def near(la, lo, reach, kind=None, names=None):
        """Yakındakiler [(uzaklık, yer)], yakından uzağa. kind: yalnız bankalar ya da akaryakıt; names: yalnız bu sözcüklerden biri geçenler (zincir adları)."""
        if names: a, b = int(la * 200), int(lo * slim / 7.5); found = {x[0]: x for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for t in names for x in wide.get((t, i, j), ())}.values()
        elif kind: a, b = int(la * 200), int(lo * slim / 7.5); found = [x for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for x in grid.get((kind, i, j), ())]
        else: a, b, r = int(la * 1500), int(lo * slim), int(reach / 74) + 1; found = [x for i in range(a - r, a + r + 1) for j in range(b - r, b + r + 1) for x in grid.get((i, j), ())]
        k = math.cos(math.radians(la)); out = []
        for x in found:
            if x[1] == 'charge' != kind and not names: continue  # şarj istasyonu yanındaki dükkânın karşılığı olamaz
            d = math.hypot(la - x[2], (lo - x[3]) * k) * 111195
            if d < reach: out.append((d, x))
        out.sort(key=lambda e: (e[0], e[1][0])); return out
    def same(name, c, tight, family, chain, d, x):
        """Aynı yerin iki kaynakta farklı yazılmış adı: "Miss Millies Fried Chicken" ile "Miss Millie's", "Publix Super Markets" ile "Publix"."""
        both = c & x[4]; mine = FAMILY.get(x[1]) == family; text = f' {plain(name)} '
        if family == 'learn' and mine and d < 200:
            long = lambda t: ''.join(SHORT.get(w, w) for w in t.split()); a, b = long(text).replace(' ', ''), long(x[5]).replace(' ', '')
            if a and alike(a, b, .9): return True
        if d < 60 and any(w.search(text) and w.search(x[5]) for w in SOLE): return True
        if chain and both and (c <= x[4] or x[4] <= c) and (mine or d < 60): return True
        if d > 60: return False
        if c == x[4] and not c <= GENERIC: return True
        if family == 'mail' and mine and both and d < 25: return True   # Paczkomat ile Appkomat
        if min(len(tight), len(x[6])) > 6 and (tight in x[6] or x[6] in tight): return True
        # Harf hatası: "La Frateria" ile "La Fratteria", "Addidas" ile "adidas".
        if mine and d < 40 and min(len(tight), len(x[6])) > 5 and alike(tight, x[6], .8 if d < 10 else .87): return True
        rare = [t for t in both if len(t) > 3 and told[t] <= often]; return bool(rare) and (mine or len(both) > 1) and (c <= x[4] or x[4] <= c or (d < 40 and len(both) * 2 >= min(len(c), len(x[4]))))
    for path in sorted(glob.glob(f'{folder}/*.jsonl.gz')):
        source = os.path.basename(path)[:-9]; everything = [json.loads(l) for l in gzip.open(path, 'rt', encoding='utf8')]; count = Counter(); former = {}; rough = source in ('gb-food', 'gb-care')  # İngiltere'nin listesinde konum, posta kodunun ortasıdır
        chains = {k for k, v in Counter(r['name'] for r in everything if 'name' in r).items() if v >= 20}; bare = lambda t: re.sub(r' (bank|bank trust|bank and trust|trust company|bank trust company)$', '', t)
        for r in everything:
            for o in r.get('old', ()) if 'name' not in r else (): former[plain(o)] = r['brand']; former.setdefault(bare(plain(o)), r['brand'])
        mine = [r for r in everything if 'name' in r and w <= r['lon'] <= e and s <= r['lat'] <= n]; del everything
        for r in mine:
            if r['kind'] == 'fuel': r['kind'] = 'charge' if source.endswith('charge') else plug.kind('fuel', fold(r['name']))
        if own and mine: mine = [r for r, k in zip(mine, own(np.array([r['lat'] for r in mine]), np.array([r['lon'] for r in mine]))) if k]
        apart = defaultdict(list); once = []
        for r in mine:
            key = plain(r['name']), FAMILY.get(r['kind']); reach = 25 if r['kind'] == 'post' else 60; a, b = int(r['lat'] * 600), int(r['lon'] * 400)
            if any(metres(r['lat'], r['lon'], *p) < reach for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for p in apart.get((key, i, j), ())): count['listede iki kez'] += 1; continue
            apart[key, a, b].append((r['lat'], r['lon'])); once.append(r)
        mine = once; new, taken = [], set(); wide.clear(); sought.clear(); sought.update(t for name in {r['name'] for r in mine} & chains for t in split(name))
        if sought:
            for key, cell in grid.items():
                if len(key) == 2:
                    for x in cell: spread(x)
        def rivals(r):
            """Zincirin bu şubesi olabilecek yerler: (uzaklık, sıra)."""
            la, lo, kind, c, p = r['lat'], r['lon'], r['kind'], core(r['name']), plain(r['name']); words = p.split()
            for d, x in near(la, lo, 500 if FAMILY.get(kind) == 'buy' and kind != 'fuel' else 300, names=c | set(words[:1])):  # büyük mağazanın adresi yoldadır, kendisi otoparkın dibinde
                if (kind == 'charge') != (x[1] == 'charge'): continue
                if f' {p} ' in x[5] or ((c <= x[4] or x[4] <= c) and (FAMILY.get(x[1]) == FAMILY.get(kind) or d < 60)): yield d, x[0]
        # Haritadaki bir yer, zincirin iki şubesinin birden karşılığı olamaz: yan yana sokaklarda iki Starbucks olabilir.
        pairs = sorted((d, k, i) for k, r in enumerate(mine) if r['name'] in chains and r['kind'] not in ('bank', 'charge') for d, i in rivals(r)); found = set()
        for d, k, i in pairs:
            if k not in found and i not in taken: found.add(k); taken.add(i)
        crowded = {k for _, k, _ in pairs} - found
        for k, r in enumerate(mine):
            name, kind, la, lo = r['name'], r['kind'], r['lat'], r['lon']; family, c, tight, chain = FAMILY.get(kind), core(name), ''.join(split(name)), name in chains
            if kind == 'charge':
                net = NETS.search(plain(name)); there = [x for _, x in near(la, lo, 60, 'charge')]
                hit = any(not net or not (m := NETS.search(x[5])) or m[0] == net[0] for x in there) or (net and any(net[0] in x[5] for _, x in near(la, lo, 200, 'charge')))
            elif kind == 'bank':
                there = [(d, x) for d, x in near(la, lo, 350, 'bank') if ' atm ' not in x[5]]; hit = any(d < 90 or c <= x[4] or x[4] <= c for d, x in there)
                for d, x in there:  # birleşen bankanın şubesi hâlâ eski adıyla yazıyor
                    if d < 90 and x[0] < len(rows) and x[0] not in renamed and former.get(plain(rows[x[0]][1])) == name: renamed[x[0]] = name; count['adı yenilenen'] += 1
            # Haritadaki şubeyi listenin başka satırı aldıysa bu ikinci bir şubedir; ama dibindeyse aynı yer iki kez yazılmıştır (Mercedes-Benz ile Mercedes-Benz Vans).
            elif k in found or k in crowded: hit = k in found or any(c <= x[4] or x[4] <= c or kind == x[1] == 'fuel' or same(name, c, tight, family, False, d, x) for d, x in near(la, lo, 25 if kind == 'post' else 60))
            else:
                hit = have.find(name, kind, la, lo, r.get('town', ''), True) or any(same(name, c, tight, family, chain, d, x) for d, x in near(la, lo, 200 if family == 'learn' else 60)) or (chain and any(same(name, c, tight, family, chain, d, x) for d, x in near(la, lo, 300, names=c))) or (kind == 'fuel' and bool(near(la, lo, 50, 'fuel')))
            # Zincir olmayan bir dükkânın adaşı bir kilometre içindeyse aynı dükkândır: iki kaynaktan birinin konumu kabadır ya da dükkân taşınmıştır.
            if not hit and not chain and kind not in ('fuel', 'bank', 'post') and 0 < len(twins := alone.get((c, family), ())) < 4: hit = min(metres(la, lo, *p) for p in twins) < 1000
            if hit: count['zaten var'] += 1; continue
            put(len(rows) + len(fresh) + len(new), kind, name, '', la, lo); have.add(name, kind, la, lo, r.get('town', '')); new.append(r)
        checks = judge.check([(r.get('address'), r['lat'], r['lon']) for r in new], first) if new else []; doors = doors_of({(c[0], c[2]) for c in checks if c and c[2]})
        for r, c in zip(new, checks):
            la, lo, level, street, number = r['lat'], r['lon'], 0, '', ''; at = la, lo
            if c and c[1] <= (400 if rough else 150): street, number = c[0], c[2]
            house = min(((metres(la, lo, *p), p) for p in doors.get((street, number), ())), default=None) if street and number else None
            if house and house[0] < (600 if rough else 150): la, lo = house[1]; count['kapısına kondu'] += 1
            elif rough: level = -1; number = ''
            elif c and c[1] > 60: number = ''
            if r.get('doubt') or core(r['name']) <= GENERIC: level = -1  # yalnız ne olduğunu söyleyen ad ("Bazar", "Peluquería") aramada adı olanların önüne geçmez
            fresh.append((r['kind'], r['name'], street, number, la, lo, level, r.get('town', ''), [])); log.append((source, *at)); count['eklenen'] += 1
        say('resmî liste', source, len(mine), dict(count))
    if path := os.environ.get('OFFICIAL_LOG'):  # eklenenlerin dökümü, yanlarında duran aynı işteki yerlerle: kopya var mı diye bakmak için
        names = defaultdict(list)
        for i, r in enumerate(rows):
            if r[0] in FAMILY and i not in gone: names[core(r[1])].append((r[4], r[5]))
        far = lambda name, la, lo: min((round(metres(la, lo, *p)) for p in names.get(core(name), ())), default=99999)  # aynı adlı en yakın yer: çoğu bir iki sokak ötedeyse listenin konumu kabadır
        with open(path, 'w', encoding='utf8') as f:
            for x, (source, la, lo) in zip(fresh, log): print(source, x[0], x[1], f'{x[2]} {x[3]}', x[6], far(x[1], la, lo), [(round(d), rows[y[0]][1]) for d, y in near(la, lo, 60) if y[0] < len(rows) and FAMILY.get(y[1]) == FAMILY.get(x[0])][:4], sep='\t', file=f)
            for i, name in renamed.items(): print('ad', rows[i][1], '→', name, sep='\t', file=f)
    return fresh, renamed


def nl_charge(folder):
    points = []
    for f in json.loads(gzip.decompress(get('https://opendata.ndw.nu/charging_point_locations.geojson.gz')))['features']:
        q = f['properties']; x = f['geometry']['coordinates']; p = spot(x[1], x[0]); name = sign(next((q[k] for k in ('operatorName', 'operator_name', 'operator', 'cpo', 'ownerName', 'owner_name', 'subOperatorName') if isinstance(q.get(k), str) and q[k].strip()), ''))
        if p and len(name) > 1: points.append((name if PLUGWORD.search(name) else f'{name} Laadpaal', *p, q.get('address') or '', q.get('city') or ''))
    print(len(points), 'nokta'); write(folder, 'nl-charge', [dict(name=n, kind='charge', lat=la, lon=lo, address=a, town=t) for n, la, lo, a, t, _ in sites(points)])


# ---------------------------------------------------------------- zincirlerin kendi listeleri
LANDS = set('ad al at ax ba be bg by ca ch cy cz de dk ee es fi fo fr gb ge gg gi gr hr hu ie im is it je li lt lu lv mc md me mk mt nl no pl pr pt ro rs se si sk sm tr ua us va vi xk'.split())
PUBLIC = set('car_rental cinema theatre townhall courthouse police fire_station community_centre car_wash driving_school events_venue place_of_worship casino nightclub social_facility vehicle_inspection'.split())
SKIP = set('atm vending_machine post_box letter_box telephone parking parking_space bench waste_basket recycling drinking_water toilets bicycle_parking bicycle_rental'.split())
OWN_NAME = {'hotel', 'health', 'school', 'sight', 'place', 'sport', 'library', 'park'}  # adı markanın değil şubenin olan yerler; büroda ad çoğu kez temsilcinin kendi adıdır, marka yazılır
# Aynı koşulla paylaşım isteyenler ve konumu kaba olanlar: İtalya'nın eczane kütüğündeki eczanelerin hepsi haritada zaten var (943'e 1.005), ama başka adla ve yüzlerce metre ötede; eklense her biri iki kez çıkardı.
LEAVE = {'zurich_tourism_ch', 'la_poste_post_boxes_fr', 'gov_salute_farmacie_it', 'gov_salute_parafarmacie_it'}
# Adı yalnız semtin adı olan şubede marka yazılır ("Warwick" yerine "AFC Urgent Care"); işini söyleyen ad kalır.
TELLING = re.compile(r'hospital|clinic|klinik|medic|health|centre|center|surgery|practice|care|dental|dentist|cinema|theat|station|depot|police|fire|church|court|gym|fitness|club|pool|leisure|sport|arena|stadium|garage|motors|testing|\bmot\b|museum|hall|centro|centrum|zentrum|praxis|kino')
def atp_part(job):
    import zipfile
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from places import LOOKUP
    path, names, *part = job; out, terms, drop = defaultdict(list), Counter(), Counter()
    with zipfile.ZipFile(path) as z:
        for n in names:
            if n.rsplit('/', 1)[-1][:-8] in LEAVE: continue
            with z.open(n) as f:
                for line in io.TextIOWrapper(f, encoding='utf8'):
                    line = line.strip().rstrip(',')
                    if '"dataset_attributes"' in line[:4000] and not line.startswith('{"type": "Feature"') and not line.startswith('{"type":"Feature"'):
                        if m := re.search(r'"license(?::name)?":\s*"([^"]+)"', line): terms[m[1], n.rsplit('/', 1)[-1][:-8]] += 1
                    if not re.match(r'\{\s*"type":\s*"Feature"\s*[,}]', line): continue   # boşluklu da boşluksuz da yazılıyor
                    try: d = json.loads(line)
                    except ValueError: continue
                    p, g = d['properties'], d.get('geometry'); land = (p.get('addr:country') or '').lower(); kind = None
                    if land not in LANDS or p.get('end_date') or not g or g.get('type') != 'Point' or p.get('amenity') in SKIP: continue
                    for key in ('amenity', 'shop', 'tourism', 'leisure', 'healthcare', 'craft', 'office'):
                        if v := p.get(key):
                            kind = 'place' if key == 'amenity' and v in PUBLIC else 'school' if v == 'childcare' else None if v in ('artwork', 'viewpoint', 'information', 'garden', 'pitch', 'playground') else LOOKUP.get((key, v)) or LOOKUP.get((key, '*'))
                            break
                    at = spot(g['coordinates'][1], g['coordinates'][0])
                    if not kind or not at: drop[land] += 1; continue
                    brand, name = (p.get('brand') or p.get('operator') or '').split(';')[0].strip(), (p.get('name') or '').strip()
                    if p.get('amenity') == 'charging_station': name = brand or name; name += '' if not name or PLUGWORD.search(name) or CHARGER.search(fold(name)) else ' EV Charging'
                    elif brand and (not name or fold(brand) not in fold(name)) and (not name or kind not in OWN_NAME or (kind in ('health', 'place', 'sport') and not TELLING.search(fold(name)))): name = brand
                    if not 1 < len(name) <= 64: continue
                    street = p.get('addr:street_address') or ' '.join(filter(None, (p.get('addr:housenumber'), p.get('addr:street')))) or p.get('addr:full') or ''
                    out[land].append(dict(name=title(re.sub(r'\s+', ' ', name)), kind=kind, lat=at[0], lon=at[1], address=street[:90], town=(p.get('addr:city') or '')[:40]))
    if not part: return out, terms, drop
    # Satırlar milyonları bulur: ülke ülke geçici dosyaya yazılır, ana sürece yalnız sayılar döner.
    for land, rows in out.items():
        with open(f'{part[0]}/{land}-{part[1]}.jsonl', 'w', encoding='utf8') as f: f.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
    return {land: len(rows) for land, rows in out.items()}, terms, drop


def atp(folder):
    import tempfile, zipfile; from concurrent.futures import ProcessPoolExecutor
    runs = json.loads(get('https://alltheplaces-data.openaddresses.io/runs/history.json')); runs = sorted((r for r in runs if (r.get('total_lines') or 0) > 3e7 and r['spiders'] > 5000), key=lambda r: r['run_id'])[-1]; print(runs['run_id'], runs['spiders'], 'liste', runs['total_lines'], 'satır', flush=True)
    path = f'{tempfile.gettempdir()}/atp.zip'; urllib.request.install_opener(urllib.request.build_opener())
    with urllib.request.urlopen(urllib.request.Request(runs['output_url'], headers=AGENT), timeout=300) as src, open(path, 'wb') as dst:
        while block := src.read(1 << 22): dst.write(block)
    with zipfile.ZipFile(path) as z: files = sorted((i for i in z.infolist() if i.filename.endswith('.geojson')), key=lambda i: -i.file_size)
    parts = tempfile.mkdtemp(); n = max(8, len(files) // 60); jobs = [(path, [i.filename for i in files[k::n]], parts, k) for k in range(n)]; lands, terms, drop = Counter(), Counter(), Counter()
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        for out, t, d in pool.map(atp_part, jobs): lands.update(out); terms.update(t); drop.update(d)
    os.remove(path); print('lisans yazan listeler', sorted(terms)[:400]); print('yolculuk hedefi olmayan', sum(drop.values()), 'okunan', sum(lands.values()), flush=True)
    for land in sorted(lands):
        rows, seen = [], set()
        for k in range(n):
            if not os.path.exists(part := f'{parts}/{land}-{k}.jsonl'): continue
            for line in open(part, encoding='utf8'):
                # Aynı dükkânı iki ayrı liste de veriyor olabilir (zincirin kendi listesi ve çatı kuruluşununki).
                r = json.loads(line); key = fold(r['name']), round(r['lat'], 4), round(r['lon'], 4)
                if key not in seen: seen.add(key); rows.append(r)
            os.remove(part)
        write(folder, f'{land}-atp', rows)


# ---------------------------------------------------------------- şarj istasyonları, bütün ülkeler
HOUSING = re.compile(r'\b(site|sitesi|siteleri|konut(lar)?i?|toki|residen[cz]e|residans|rezidans|apart\w*|apt|evleri|villalari|as oy|asunto oy|asoy|taloyhtio|brf|bostadsratt\w*|condomini\w*|comunidad de propietarios)\b')  # kapısı yalnız oturanlara açık olabilir
CODES = re.compile(r'\s*\bAsset No\.?\s*\w*|\b[A-Z]{2,4}-\d{4,6}(/\d+)*\b')
CURRENT = re.compile(r'(?i)[\s,|–—-]*\b((ac|dc|hpc)\b[\s\d.,x]*(kw)?|\d+([.,]\d+)?\s*kw)\s*$|\s*[#(\[]\s*\d*\s*[)\]]?\s*$')
def ocm_charge(folder):
    """Kendi kütüğü olmayan ülkeler. Yalnız açık lisanslı katkılar alınır; kaldırılmış, tasarlanan ve herkese açık olmayan istasyonlar girmez, yıllardır doğrulanmayanlar az emin sayılır."""
    import tarfile; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from overture import tidy; from plug import CYCLE
    raw, about = defaultdict(list), {}
    with tarfile.open(fileobj=io.BytesIO(get('https://codeload.github.com/openchargemap/ocm-export/tar.gz/refs/heads/main')), mode='r:gz') as t:
        for m in t:
            part = m.name.split('/')
            if not m.isfile() or not m.name.endswith('.json') or part[1] != 'data': continue
            if part[-1] == 'referencedata.json': about = json.load(t.extractfile(m)); continue
            if part[2].lower() in LANDS - {'us', 'ca', 'de', 'fr', 'nl'}:
                try: raw[part[2].lower()].append(json.load(t.extractfile(m)))
                except ValueError: pass
    free = {p['ID'] for p in about['DataProviders'] if (p.get('IsOpenDataLicensed') or re.fullmatch(r'CC.?(0|BY)', p.get('License') or '')) and not re.search(r'non.?commercial|by-nc', p.get('License') or '', re.I)}
    runs = {o['ID']: re.sub(r'\s*\([^)]*\)\s*$', '', o['Title'] or '').strip() for o in about['Operators']}; homes = {o['ID'] for o in about['Operators'] if 'Private Residence' in (o['Title'] or '')}
    for land, items in sorted(raw.items()):
        points, drop = [], Counter()
        for r in items:
            a = r.get('AddressInfo') or {}; p = spot(a.get('Latitude'), a.get('Longitude')); state = r.get('StatusTypeID') or 0; seen = (r.get('DateLastVerified') or r.get('DateLastStatusUpdate') or r.get('DateCreated') or '')[:4]
            why = 'lisans' if r.get('DataProviderID') not in free else 'yeri yok' if not p else 'çalışmıyor' if state not in (0, 10, 20, 30, 50, 75) else 'herkese açık değil' if r.get('UsageTypeID') in (2, 3, 6) or r.get('OperatorID') in homes else 'eski' if seen < '2018' else None
            if why: drop[why] += 1; continue
            net = runs.get(r.get('OperatorID'), ''); name = re.sub(r'\s+', ' ', a.get('Title') or '').strip(' ,;|-–"\''); line = re.sub(r'\s+', ' ', a.get('AddressLine1') or '').strip(' ,'); town = (a.get('Town') or '').strip()
            for _ in range(2): name = CURRENT.sub('', CODES.sub('', name)).strip(' ,;|-–')
            # Baştan sona büyük harfle yazılmış parçalar okunur yazıma çevrilir; işletmecinin adı kendi yazılışıyla kalır.
            name = ' - '.join(net if net and fold(p) == fold(net) else tidy(p, land == 'tr') if sum(c.isupper() for c in p) > 4 and p == p.upper() else p for p in re.split(r'\s+[-–|]+\s+', name) if p); name = re.sub(r'^(\w+) \1\b', r'\1', name)
            if not name or fold(name) in (fold(line), fold(town)) or re.match(r'\d+[ ,]', name) or name.startswith(('http', 'www')): name = net or name
            if net and net.lower() not in name.lower() and not ((f := fold(net).split()) and (f[0] in fold(name).split() or ''.join(f) in fold(name).replace(' ', ''))): name = f'{net} {name}'
            name = name[:80].strip()
            if not name or len(name) < 2 or CYCLE.search(fold(name)): drop['adı yok'] += 1; continue
            points.append((name, *p, line[:90], (town[:40], seen < '2022' or state in (0, 30) and r.get('DataProviderID') == 18 or bool(HOUSING.search(fold(name))))))
        print(land, len(items), dict(drop)); write(folder, f'{land}-ocm-charge', [dict(name=n, kind='charge', lat=la, lon=lo, address=a, town=t[0], doubt=1 if t[1] else None) for n, la, lo, a, t, _ in sites(points)])


# ---------------------------------------------------------------- işyeri kütükleri
def by_code(rules):
    """Etkinlik kodunun başından uygulamadaki tür: en uzun eşleşen kazanır."""
    table = {c: k for k, codes in rules.items() for c in codes.split()}; return lambda code: next((table[code[:n]] for n in range(len(code), 1, -1) if code[:n] in table), None)
FRENCH = by_code({'food': '56.10 56.30', 'groceries': '47.11 47.21 47.22 47.23 47.24 47.25 47.29 10.71 10.13', 'fuel': '47.30', 'pharmacy': '47.73', 'hardware': '47.52', 'garden': '47.76', 'library': '47.61 91.01', 'hotel': '55.10 55.20', 'place': '55.30 59.14 90.04 93.21', 'health': '86.10 86.21 86.22 86.23 75.00 87',
                  'laundry': '96.01', 'bank': '64.19', 'post': '53.10', 'sport': '93.11 93.13', 'sight': '91.02 91.03', 'school': '85 88.91', 'shop': '47.19 47.26 47.41 47.42 47.43 47.51 47.53 47.54 47.59 47.62 47.63 47.64 47.65 47.71 47.72 47.74 47.75 47.77 47.78 47.79 96.02 96.04 45.11 45.20 45.32 45.40 95',
                  'office': '84 66.22 65.12 68.31 69.10 69.20 71.20 77.11 79.11 82.92'})
def fr_sirene(folder):
    import duckdb
    base = 'https://www.data.gouv.fr/api/1/datasets/'; files = lambda name: json.loads(get(f'{base}{name}/'))['resources']
    spots = next(r['url'] for r in files('geolocalisation-des-etablissements-du-repertoire-sirene-pour-les-etudes-statistiques') if r['format'] == 'parquet'); stock = next(r['url'] for r in files('base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret') if r['format'] == 'parquet' and re.search(r'StockEtablissement\b', r['title']))
    for url, path in ((spots, 'geo.parquet'), (stock, 'stock.parquet')):
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=300) as src, open(path, 'wb') as dst:
            while block := src.read(1 << 22): dst.write(block)
    raw = duckdb.connect().execute("""SELECT coalesce(enseigne1Etablissement, denominationUsuelleEtablissement) AS name, activitePrincipaleEtablissement, numeroVoieEtablissement, typeVoieEtablissement, libelleVoieEtablissement, libelleCommuneEtablissement, y_latitude, x_longitude, qualite_xy, trancheEffectifsEtablissement NOT IN ('NN', '00') AND anneeEffectifsEtablissement >= year(today()) - 3, enseigne1Etablissement IS NOT NULL AND year(dateCreationEtablissement) >= year(today()) - 3
        FROM 'stock.parquet' s JOIN 'geo.parquet' g USING (siret) WHERE etatAdministratifEtablissement = 'A' AND statutDiffusionEtablissement = 'O' AND coalesce(enseigne1Etablissement, denominationUsuelleEtablissement) IS NOT NULL AND CAST(qualite_xy AS VARCHAR) IN ('11', '12') ORDER BY 10 DESC, dateCreationEtablissement DESC""").fetchall(); rows, seen, drop = [], set(), Counter()
    for f in ('geo.parquet', 'stock.parquet'): os.remove(f)
    # Kütükte kapanıp silinmemiş çok dükkân var (2022'de batan Camaieu'nün 968 şubesi hâlâ "açık"); çalışanı bildirilen ise gerçekten açıktır (o 968'in 5'i).
    # Çalışanı olmayanların çoğu evinden çalışan kişilerdir; yalnız tabelası olan yeni lokanta, fırın ve benzerleri alınır.
    for name, code, number, way, street, town, la, lo, quality, staffed, young in raw:
        kind, p, name = FRENCH(code or ''), spot(la, lo), sign(name)
        if not kind or not p or len(name) < 2 or re.fullmatch(r'[\W\d_]*', name): drop['tür dışı'] += 1; continue
        if not staffed and not (young and number and str(quality) == '11' and kind in ('food', 'groceries', 'pharmacy', 'laundry', 'hotel')): drop['açık olduğu belli değil'] += 1; continue
        door = (town, street, number, FAMILY.get(kind))
        if number and (door, kind) in seen and (not staffed or (door, fold(name)) in seen): drop['aynı kapıdaki ikinci kayıt'] += 1; continue
        seen.update(((door, kind), (door, fold(name)))); rows.append(dict(name=name, kind='coffee' if kind == 'food' and COFFEE.search(name) else kind, lat=p[0], lon=p[1], address=title(' '.join(filter(None, (number, WAYS.get(way or '', way), street)))), town=title(town or '')[:40], doubt=None if staffed and str(quality) == '11' else 1))
    print(len(raw), 'kayıt', dict(drop)); write(folder, 'fr-sirene', rows)
WAYS = {'AV': 'AVENUE', 'BD': 'BOULEVARD', 'PL': 'PLACE', 'RTE': 'ROUTE', 'CHE': 'CHEMIN', 'IMP': 'IMPASSE', 'ALL': 'ALLEE', 'CRS': 'COURS', 'SQ': 'SQUARE', 'FG': 'FAUBOURG', 'QU': 'QUARTIER', 'PASS': 'PASSAGE', 'RPT': 'ROND POINT', 'CC': 'CENTRE COMMERCIAL', 'ZA': 'ZA', 'ZI': 'ZI', 'LD': '', 'LOT': 'LOTISSEMENT', 'RES': 'RESIDENCE'}


NORSE = by_code({'food': '56.1 56.3', 'groceries': '47.11 47.2 10.71', 'fuel': '47.3', 'pharmacy': '47.73', 'hardware': '47.52', 'garden': '47.76', 'library': '47.61 91.11 91.01', 'hotel': '55.1 55.2', 'place': '55.3 59.14 90.04 93.21', 'health': '86 75.0 87', 'laundry': '96.10 96.01', 'bank': '64.19', 'post': '53.1', 'sport': '93.11 93.13', 'sight': '91.02 91.2', 'school': '85.1 85.2 85.3 85.4 88.91',
                 'shop': '47.12 47.19 47.4 47.5 47.6 47.7 47.8 96.02 96.2 45.1 45.2 95', 'office': '84 65 68.3 69 77.1 79.1'})
def no_register(folder):
    import tempfile, zipfile
    path = f'{tempfile.gettempdir()}/adresse.zip'; open(path, 'wb').write(get('https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/CSV/Basisdata_0000_Norge_4258_MatrikkelenAdresse_CSV.zip')); doors = {}
    with zipfile.ZipFile(path) as z, z.open(next(n for n in z.namelist() if n.lower().endswith('.csv'))) as f:
        for r in csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'), delimiter=';'):
            if r.get('adressenavn') and r.get('nummer'): doors[r['postnummer'].zfill(4), fold(r['adressenavn']), r['nummer'] + (r.get('bokstav') or '').upper()] = r['Nord'], r['Øst']
    print(len(doors), 'adres', flush=True); rows, drop = [], Counter()
    for r in csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(get('https://data.brreg.no/enhetsregisteret/api/underenheter/lastned/csv'))), encoding='utf-8-sig')):
        kind = NORSE(r['naeringskode1.kode'] or ''); address = r['beliggenhetsadresse.adresse'] or ''
        if not kind or r['nedleggelsesdato'] or r['harRegistrertAntallAnsatte'] != 'true' or r['beliggenhetsadresse.landkode'] != 'NO': continue
        m = re.search(r'([^\W\d_][^\d;,]*?)\s+(\d+)\s*([A-Za-z])?\b', address); at = m and doors.get((r['beliggenhetsadresse.postnummer'], fold(m[1]), m[2] + (m[3] or '').upper())); p = at and spot(*at); name = sign(re.sub(r'\s+(AS|ASA|SA|ANS|DA|ENK|NUF|BA)\b(?: AVD\.?)?', '', r['navn']))
        if not p or len(name) < 2: drop['adresi bulunamadı'] += 1; continue
        rows.append(dict(name=name, kind='coffee' if kind == 'food' and COFFEE.search(name) else kind, lat=p[0], lon=p[1], address=f'{m[1]} {m[2]}{m[3] or ""}', town=title(r['beliggenhetsadresse.poststed'] or '')))
    os.remove(path); print(dict(drop)); write(folder, 'no-register', rows)


def gb_care(folder):
    import zipfile; import xml.etree.ElementTree as ET
    page = get('https://www.cqc.org.uk/about-us/transparency/using-cqc-data').decode('utf8', 'replace'); url = next(u for u in re.findall(r'href="([^"]+\.ods)"', page) if 'Active' in u); T = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'; rows, head = [], None
    with zipfile.ZipFile(io.BytesIO(get(url.replace('&amp;', '&')))) as z, z.open('content.xml') as f:
        for _, row in ET.iterparse(f):
            if row.tag != T + 'table-row': continue
            cells = []
            for c in row:
                n = int(c.get(T + 'number-columns-repeated', 1)); cells += [''.join(c.itertext()).strip()] * min(n, 200 - len(cells))
                if len(cells) >= 200: break
            row.clear()
            if head is None or 'Location Name' in cells:
                if 'Location Name' in cells: head = {h: i for i, h in enumerate(cells)}
                continue
            v = lambda h: cells[head[h]] if h in head and head[h] < len(cells) else ''; p = spot(v('Location Latitude'), v('Location Longitude')); name = sign(v('Location Name'))
            does = {h[15:].strip() for h in head if h.startswith('Service type - ') and v(h) == 'Y'}; home = {'Domiciliary care service', 'Supported living service', 'Extra Care housing services', 'Shared Lives', 'Hospice services at home', 'Community health care services - Nurses Agency only', 'Remote clinical advice service', 'Mobile doctors service'}
            # Adı yalnız kapı numarası olanlar birinin evidir, yazılmaz; evde bakım şirketleri sağlık değil büro sayılır.
            if p and len(name) > 2 and not name[0].isdigit() and 'omiciliary' not in name and v('Location Type/Sector') != 'Independent Ambulance': rows.append(dict(name=name, kind='office' if does and does <= home else 'health', lat=p[0], lon=p[1], address=', '.join(filter(None, (v('Location Street Address'), v('Location Address Line 2')))), town=v('Location City')))
    write(folder, 'gb-care', rows)


# Yemekhane, dernek lokali, sinema büfesi: kimse oraya yol tarifi almaz, gidecek olan binanın kendi adını arar.
CANTEEN = re.compile(r"school|cater|commissary|\bcamp\b|nursing|day ?care|senior|\bunit\b|nutrition|\belks\b|\bvfw\b|legion|\bflik\b|aramark|sodexo|compass group|cafeteria|snack ?bar|concession|golf|country club|stadium|arena|hospital|food service|theat(er|re)|\bchurch\b|fire (dep|co)|\bfd\b|volunteer|university|college", re.I)
def us_food(folder):
    rows, seen = [], set()
    def pages(url, fields, once=''):
        at = 0
        while part := json.loads(get(f'{url}?$select={fields}&$limit=20000&$offset={at}&$order={fields.split(",")[0]}{once}')): yield from part; at += 20000
    few = 'camis,dba,boro,building,street,cuisine_description,latitude,longitude'
    for r in pages('https://data.cityofnewyork.us/resource/43nn-pn8j.json', few, f'&$group={few}'):
        p = spot(r.get('latitude'), r.get('longitude')); name = sign(r.get('dba') or '')
        if r['camis'] in seen or not p or len(name) < 2: continue
        seen.add(r['camis']); rows.append(dict(name=name, kind='coffee' if COFFEE.search(name) or 'Coffee' in (r.get('cuisine_description') or '') else 'food', lat=p[0], lon=p[1], address=title(f"{r.get('building', '')} {r.get('street', '')}".strip()), town=r.get('boro') or ''))
    for r in pages('https://health.data.ny.gov/resource/cnih-y5dw.json', 'nys_health_operation_id,permitted_d_b_a,operation_name,facility,facility_address,address,city,description,location1'):
        x = r.get('location1') or {}; p = spot(*(x['coordinates'][::-1] if 'coordinates' in x else (x.get('latitude'), x.get('longitude')))); name = sign(r.get('permitted_d_b_a') or r.get('operation_name') or r.get('facility') or '')
        if r.get('nys_health_operation_id') in seen or not p or len(name) < 2 or not (r.get('description') or '').startswith('Food Service Establishment') or CANTEEN.search(f"{name} {r.get('description', '')}"): continue
        seen.add(r.get('nys_health_operation_id')); rows.append(dict(name=name, kind='coffee' if COFFEE.search(name) else 'food', lat=p[0], lon=p[1], address=title(r.get('facility_address') or r.get('address') or ''), town=title(r.get('city') or '')))
    write(folder, 'us-food', rows)


def utm(x, y, zone):
    """ETRS89/WGS84 UTM (kuzey) → enlem, boylam."""
    a, f, k0 = 6378137.0, 1 / 298.257223563, .9996; e2 = f * (2 - f); ep = e2 / (1 - e2); e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2)); m = y / k0; mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    p = mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu) + (151 * e1 ** 3 / 96) * math.sin(6 * mu); s, c, t = math.sin(p), math.cos(p), math.tan(p)
    n = a / math.sqrt(1 - e2 * s * s); r = a * (1 - e2) / (1 - e2 * s * s) ** 1.5; q = ep * c * c; d = (x - 500000) / (n * k0)
    la = p - n * t / r * (d * d / 2 - (5 + 3 * t * t + 10 * q - 4 * q * q - 9 * ep) * d ** 4 / 24 + (61 + 90 * t * t + 298 * q + 45 * t ** 4 - 252 * ep - 3 * q * q) * d ** 6 / 720)
    lo = (d - (1 + 2 * t * t + q) * d ** 3 / 6 + (5 - 2 * q + 28 * t * t - 3 * q * q + 8 * ep + 24 * t ** 4) * d ** 5 / 120) / c; return math.degrees(la), zone * 6 - 183 + math.degrees(lo)


# İspanya'nın etkinlik kodları Fransa'nınkiyle aynı temelden gelir (NACE), noktasız yazılır: 561001.
SPANISH = by_code({'food': '5610 5630', 'groceries': '4711 4721 4722 4723 4724 4725 4729 1071', 'fuel': '4730', 'pharmacy': '4773', 'hardware': '4752', 'garden': '4776', 'library': '4761 9101 9105', 'hotel': '551', 'place': '5914 9004 9001 9321 9002', 'health': '861 862 869 750 87', 'laundry': '9601', 'bank': '6419', 'post': '531', 'sport': '9311 9313', 'sight': '9102 9103', 'school': '85 8891',
                   'shop': '4719 4726 4741 4742 4743 4751 4753 4754 4759 4762 4763 4764 4765 4771 4772 4774 4775 4777 4778 4779 9602 9604 4511 4519 452 4532 454 95 9609', 'office': '84 65 6622 6831 69 7120 771 791'})
def es_madrid(folder):
    base = 'https://datos.madrid.es'; found = json.loads(get(f'{base}/api/3/action/package_show?id=200085-0-censo-locales'))['result']['resources']; url = next(r['url'] for r in found if r['name'].startswith('200085-5-')); rows, seen = [], set()
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(get(url if url.startswith('http') else base + url)), encoding='utf-8-sig'), delimiter=';'):
        name, kind = sign(re.split(r'\s*/\s*(?=antes|ant\.|pto|puesto|local|\d)|\s*\(antes', r['rotulo'] or '', flags=re.I)[0]), SPANISH((r['id_epigrafe'] or '').strip()); key = r['id_local'], kind
        if r['desc_situacion_local'].strip() != 'Abierto' or not kind or key in seen or len(name) < 2 or re.search(r'^s/?r\b|^s/?n\b|sin (r[oó]tulo|nombre|actividad|identificar)|desconocid|no consta|en obras|vivienda|apartamento tur|comunidad de prop|garaje|\bpuesto \d|^(despachos?|oficinas?|almac[eé]n(es)?|local(es)?|estudios?|taller(es)?|naves?|comercio|tienda|muestra|estudios? profesional(es)?|centros? de formaci[oó]n( para el empleo)?|cerrado|reforma|uso .*)$', name, re.I): continue
        x, y = (float(r[k] or 0) for k in ('coordenada_x_local', 'coordenada_y_local'))
        if x < 1e5: x, y = (float(r[k] or 0) for k in ('coordenada_x_agrupacion', 'coordenada_y_agrupacion'))
        if x < 1e5: continue
        p = spot(*utm(x, y, 30)); seen.add(key); number = (r['num_edificio'] or '').lstrip('0'); street = title(' '.join(((r['clase_vial_edificio'] or '').strip() + ' ' + (r['desc_vial_edificio'] or '').strip()).split()))
        rows.append(dict(name=name, kind='coffee' if kind == 'food' and re.search(r'cafeter[ií]a|\bcaf[eé]\b|coffee', f"{name} {r['desc_epigrafe']}", re.I) else kind, lat=p[0], lon=p[1], address=f'{street} {number}'.strip(), town='Madrid'))
    write(folder, 'es-madrid', rows)


def us_chicago(folder):
    rows, seen, at = [], set(), 0; days = time.strftime('%Y-%m-%d')
    kinds = [('fuel', r'filling station|gasoline'), ('food', r'dining on premise|consumption of liquor|tavern|restaurant|preparation of food'), ('pharmacy', r'pharmac'), ('groceries', r'perishable food|package goods|liquor|grocer|bakery'), ('school', r"children|day care|school"), ('health', r'hospital|medical|animal care|veterinar'), ('hotel', r'hotel'), ('laundry', r'laundr|dry clean'),
             ('hardware', r'hardware|building material'), ('sport', r'fitness|gym|athletic'), ('place', r'theat|public place of amusement|bowling|cinema'), ('shop', r'retail sale|hair|nail|skin care|barber|motor vehicle repair|auto|secondhand|tobacco|jewel|furniture|clothing|repair')]
    while part := json.loads(get(f'https://data.cityofchicago.org/resource/uupf-x98q.json?$select=account_number,site_number,doing_business_as_name,address,license_description,business_activity,license_status,expiration_date,latitude,longitude&$limit=20000&$offset={at}&$order=id')):
        at += 20000
        for r in part:
            p, name, does = spot(r.get('latitude'), r.get('longitude')), sign(r.get('doing_business_as_name') or ''), f"{r.get('license_description', '')} {r.get('business_activity', '')}"; kind = next((k for k, w in kinds if re.search(w, does, re.I)), None); key = r.get('account_number'), r.get('site_number'), FAMILY.get(kind)
            if not p or not kind or len(name) < 2 or key in seen or r.get('license_status') not in ('AAI', None) or (r.get('expiration_date') or days) < days or re.search(r'peddler|shared kitchen|pop-?up|caterer|wholesale|outdoor patio|mobile food|special event|raffle|valet|towing|vending|home occupation', does, re.I) or CANTEEN.search(name) or re.search(r'heating|cooling|hvac|remodel|construct|cleaning|manage?ment|consult|invest|enterprise|holding|contract|plumb|roofing|electric(al)? |logistic|solutions|services (llc|inc)', name, re.I): continue
            seen.add(key); rows.append(dict(name=name, kind='coffee' if kind == 'food' and COFFEE.search(name) else kind, lat=p[0], lon=p[1], address=title(re.sub(r'\s+(?:\d+ ?FLOORS?|\d+(?:ST|ND|RD|TH)?(?: FL(?:OOR)?)?|BLDG.*|STE.*|UNIT.*|#.*)$', '', r.get('address') or '')), town='Chicago'))
    crowd = Counter((r['lat'], r['lon']) for r in rows)  # havalimanının yüz dükkânının hepsi tek noktada yazılı
    write(folder, 'us-chicago', [r for r in rows if crowd[r['lat'], r['lon']] <= 15])


# ---------------------------------------------------------------- Sanayi tesisleri ve yük terminalleri: sights.py eşleştirir, ad `title` alanındadır
FIRM = re.compile(r"[\s,]+(?:l\.?l\.?c|inc|incorporated|corp|corporation|co|company|l\.?p|ltd|limited|ltee|ltée|limitée|limitee|plc|ulc|inc\. ?/ ?ltd)\.?$", re.I)
def works(name):
    """Kütükteki unvandan aranacak ad: "POE ASPHALT PAVING INC." → "Poe Asphalt Paving"."""
    name = re.sub(r'\s+', ' ', (name or '').replace('`', "'")).strip(' "\'.,-*')
    if m := re.search(r'(?i)[\s(]d\W?b\W?a\b\W*(.{4,})$', name): name = m[1].strip(' )')  # "X Inc dba Pet Dairy": tabelada ikincisi yazar
    while FIRM.search(name): name = FIRM.sub('', name).strip(' "\'.,-')
    return title(name)


REST = re.compile(r'\b(rest|welcome|service|plaza|truck|parking|weigh|travel|turnout|scenic|visitor|center|area)\b', re.I)
def ntad(layer):
    out, base = [], f'https://services.arcgis.com/xOi1kZaI0eWDREZv/arcgis/rest/services/{layer}/FeatureServer/0/query?where=1%3D1&outFields=*&outSR=4326&f=json&resultRecordCount=1000&resultOffset='
    while True:
        got = json.loads(get(base + str(len(out)))); out += [{**f['attributes'], 'at': (f['geometry']['y'], f['geometry']['x'])} for f in got.get('features', ()) if f.get('geometry')]
        if not got.get('exceededTransferLimit'): return out


def us_plant(folder):
    year = time.gmtime().tm_year; rows, seen = [], set()
    def add(kind, name, at, town):
        if name and at and len(name) > 3 and (key := (fold(name), round(at[0], 3), round(at[1], 3))) not in seen: seen.add(key); rows.append({'kind': kind, 'title': name, 'lat': at[0], 'lon': at[1], 'town': town})
    for y in (year - 1, year - 2):  # yıllık bildirim ertesi yazın yayımlanır; son iki yıldan birinde bildiren tesis çalışıyordur
        for r in csv.DictReader(io.StringIO(get(f'https://data.epa.gov/efservice/downloads/tri/mv_tri_basic_download/{y}_US/csv').decode('utf8', 'replace'))): add('office', works(r['4. FACILITY NAME']), spot(r['12. LATITUDE'], r['13. LONGITUDE']), title(r['6. CITY']))
    none = lambda x: '' if str(x or '').strip().upper() in ('NA', 'N/A', 'NONE', 'NULL', '') else str(x).strip()
    for r in ntad('NTAD_Intermodal_Freight_Facilities_Pipeline_Terminals'): add('office', works(none(r['TERM_NAME']) or none(r['COMP_NAME'])), spot(*r['at']), title(none(r['CITY'])))
    for r in ntad('NTAD_Intermodal_Freight_Facilities_Rail_TOFC_COFC'): add('transit', works(none(r['TERMINAL'])), spot(*r['at']), title(none(r['CITY'])))
    for r in ntad('NTAD_Intermodal_Freight_Facilities_Marine_Roll_on_Roll_off'): add('transit', works(none(r['TERMINAL'])), spot(*r['at']), title(none(r['CITY'])))
    for r in ntad('NTAD_Ferry_Terminals'):
        if r.get('IN_OPERATION') == 1 and none(r['TERM_COUNTRY']) == 'United States' and (name := none(r['TERMINAL_NAME'])): add('transit', name if re.search(r'ferry|terminal|landing|dock|pier', name, re.I) else f'{name} Ferry Terminal', spot(*r['at']), none(r['TERM_CITY']))
    for r in ntad('NTAD_Truck_Stop_Parking'):
        name = ' '.join(none(r['nhs_rest_stop']).split())
        if re.search('[A-Za-z]{4}', name): add('parking', title(name) if REST.search(name) else f'{title(name)} Rest Area', spot(*r['at']), none(r['municipality']))
    write(folder, 'us-plant', rows)


def ca_plant(folder):
    raw = get('https://data-donnees.az.ec.gc.ca/api/file?path=%2Fsubstances%2Fplansreports%2Freporting-facilities-pollutant-release-and-transfer-data%2Fbulk-data-files-for-all-years-releases-disposals-transfers-and-facility-locations%2FNPRI-INRP_GeolocationsGeolocalisation_1993-present.csv')
    rows, seen = [], set(); year = str(time.gmtime().tm_year - 3); table = csv.reader(io.StringIO(raw.decode('utf-8-sig') if raw[:3] == b'\xef\xbb\xbf' else raw.decode('cp1252'))); next(table)
    for r in table:
        # Kuyu başları ve küçük doğal gaz istasyonları binlercedir, kimse adıyla aramaz.
        if len(r) < 15 or r[0] < year or r[14].startswith(('211', '213')) or not (at := spot(r[11], r[12])): continue
        firm, own = works(r[2]), works(r[3]); alone = len(own) < 4 or re.fullmatch(r'(?i)(head office|main|plant|usine|site|facility)?[\s#\d.-]*', own); name = firm if alone else own if fold(firm).split()[:1] == fold(own).split()[:1] or len(fold(own).split()) > 2 else f'{firm} {own}'
        if (key := (fold(name), round(at[0], 3), round(at[1], 3))) not in seen: seen.add(key); rows.append({'kind': 'office', 'title': name, 'lat': at[0], 'lon': at[1], 'town': title(r[6])})
    write(folder, 'ca-plant', rows)


def SCHOOLS(name):
    """Okul kütüğünün kısaltmaları tabeladaki gibi açılır: "Seguin El" → "Seguin Elementary"."""
    for a, b in ((r'\bEl(em)?( Sch)?$', 'Elementary School'), (r'\bEl(em)?(?= Sch)', 'Elementary'), (r'\bJ\.? ?H\.?( ?S\.?)?$', 'Junior High School'), (r'\bJr\.? (High|H)\b', 'Junior High'), (r'\bSr\.? (High|H)\b', 'Senior High'), (r'\bH\.? ?S\.?$', 'High School'), (r'\bM\.? ?S\.?$', 'Middle School'), (r'\bInt$', 'Intermediate School'),
                 (r'\bMid(?= Sch|$)', 'Middle'), (r'\bSch$', 'School'), (r'\bCtr\b', 'Center'), (r'\bAcad$', 'Academy'), (r'^ST\.?(?= )', 'St'), (r'\bPri$', 'Primary School')): name = re.sub(a, b, name, flags=re.I)
    return re.sub(r'\b(School) School\b', r'\1', name)


def us_school(folder):
    rows, seen = [], set(); base = 'https://nces.ed.gov/opengis/rest/services/'
    for layer in ('K12_School_Locations/EDGE_GEOCODE_PUBLICSCH_2425', 'K12_School_Locations/EDGE_GEOCODE_PRIVATESCH_2324', 'Postsecondary_School_Locations/EDGE_GEOCODE_POSTSECONDARYSCH_2526'):
        url = f'{base}{layer}/MapServer/0/query?where=1%3D1&f=json&'; total = json.loads(get(url + 'returnCountOnly=true'))['count']
        page = lambda at: json.loads(get(f'{url}outFields=NAME,STREET,CITY,LAT,LON&returnGeometry=false&orderByFields=OBJECTID&resultRecordCount=2000&resultOffset={at}'))['features']
        with ThreadPoolExecutor(4) as pool: found = [f['attributes'] for part in pool.map(page, range(0, total, 2000)) for f in part]
        assert len(found) > .98 * total, (layer, len(found), total)
        for r in found:
            raw = r['NAME'] or ''
            # Uzaktan eğitimin, evde okulun ve tutukevindeki sınıfın gidilecek yeri yoktur.
            if re.search(r'(?i)virtual|online|cyber|e-?learning|distance|home ?(school|bound|based)|juvenile|detention|correction|\bjail\b|prison|shelter|homeless', raw) or not (at := spot(r['LAT'], r['LON'])): continue
            name = title(re.sub(r'\s+', ' ', re.sub(r'\s*\((?:the)\)$', '', raw)).strip()); name = SCHOOLS(name); name = re.sub(r"\b(Ps|Ms|Is|Jhs|Hs|Es|Pk|Isd|Usd|Ymca|Stem|Steam|Kipp|Ucla|Ii|Iii|Iv)\b(?!')", lambda m: m[0].upper(), re.sub(r"'S\b", "'s", name))
            if len(name) > 3 and (key := (fold(name), round(at[0], 3), round(at[1], 3))) not in seen: seen.add(key); rows.append(dict(name=name, kind='school', lat=at[0], lon=at[1], address=title(r['STREET'] or ''), town=title(r['CITY'] or '')))
    write(folder, 'us-school', rows)


def us_library(folder):
    import zipfile; page = get('https://www.imls.gov/research-evaluation/surveys/public-libraries-survey-pls').decode('utf8', 'replace')
    link = max(re.findall(r'/sites/default/files/20\d\d-\d\d/pls_fy(20\d\d)_csv\.zip', page)); url = re.search(rf'/sites/default/files/20\d\d-\d\d/pls_fy{link}_csv\.zip', page)[0]; rows = []
    with zipfile.ZipFile(io.BytesIO(get('https://www.imls.gov' + url))) as z:
        name = next(i for i in z.namelist() if 'outlet' in i.lower() and i.lower().endswith('.csv')); table = list(csv.DictReader(io.StringIO(z.read(name).decode('cp1252'))))
    for r in table:
        # BS gezici kütüphanedir, BM yalnız postayla kitap yollar.
        if r['C_OUT_TY'] not in ('CE', 'BR') or not (at := spot(r['LATITUDE'], r['LONGITUD'])) or float(r['GEOSCORE'] or 0) < 85: continue
        name = title(re.sub(r'\s+', ' ', r['LIBNAME']).strip()); name = name if re.search(r'(?i)librar|biblio|archiv|athen|reading|learning', name) else re.sub(r'(?i)\s*\bbranch$', '', name) + ' Library'
        rows.append(dict(name=re.sub(r"'S\b", "'s", name), kind='library', lat=at[0], lon=at[1], address=title(r['ADDRESS'] if re.search(r'\d', r['ADDRESS']) else ''), town=title(r['CITY'])))
    write(folder, 'us-library', rows)


def lambert93(x, y):
    e, n, c, xs, ys, l0 = .0818191910428158, .725607765053267, 11754255.426096, 700000, 12655612.049876, math.radians(3); r = math.hypot(x - xs, y - ys); g = math.atan((x - xs) / (ys - y)); lat = -math.log(r / c) / n; p = 2 * math.atan(math.exp(lat)) - math.pi / 2
    for _ in range(8): p = 2 * math.atan(((1 + e * math.sin(p)) / (1 - e * math.sin(p))) ** (e / 2) * math.exp(lat)) - math.pi / 2
    return math.degrees(p), math.degrees(l0 + g / n)


def fr_public(folder):
    rows, seen, at = [], set(), {}; ways = {'R': 'Rue', 'AV': 'Avenue', 'BD': 'Boulevard', 'PL': 'Place', 'CHE': 'Chemin', 'RTE': 'Route', 'IMP': 'Impasse', 'ALL': 'Allée', 'QUAI': 'Quai', 'QU': 'Quai', 'SQ': 'Square', 'CRS': 'Cours', 'PASS': 'Passage', 'FG': 'Faubourg', 'ESP': 'Esplanade', 'GR': 'Grande Rue', 'VOIE': 'Voie', 'LOT': 'Lotissement', 'LD': 'Lieu-dit', 'RPT': 'Rond-point', 'ZA': 'ZA', 'ZAC': 'ZAC', 'ZI': 'ZI'}
    def add(kind, name, where, address, town, doubt=False):
        if where and len(name) > 3 and (key := (fold(name), round(where[0], 3), round(where[1], 3))) not in seen: seen.add(key); rows.append(dict(name=name, kind=kind, lat=where[0], lon=where[1], address=address, town=town, doubt=doubt))
    meta = json.loads(get('https://www.data.gouv.fr/api/1/datasets/finess-extraction-du-fichier-des-etablissements/')); url = next(r['latest'] for r in meta['resources'] if r['format'] == 'csv' and 'géolocalis' in r['title']); lines = [l.split(';') for l in get(url).decode('utf8', 'replace').splitlines()]
    for l in lines:
        if l[0] == 'geolocalisation' and '2154' in l[4] and l[2] and l[3]: at[l[1]] = spot(*lambert93(float(l[2]), float(l[3])))
    # Yalnız herkesin kapısından girdiği yerler: çocuk koruma, sığınma, engelli yurdu ve bağımlılık birimlerinin yeri gösterilmez.
    kinds = dict.fromkeys('620'.split(), 'pharmacy') | dict.fromkeys('101 106 355 292 161 109 362 365 122 128 129 131 141 146 126 124 603 611 132 616 617 156 223 500 202'.split(), 'health')
    for l in lines:
        if l[0] != 'structureet' or not (kind := kinds.get(l[18])): continue
        name = title(re.sub(r'(?i)^(s\.?e\.?l\.?(a\.?r\.?l|a\.?s)\.?u?|s\.?a\.?r\.?l|e\.?u\.?r\.?l|s\.?n\.?c|s\.?a\.?s\.?u?)\.?\s+', '', re.sub(r'\s+', ' ', l[4] or l[3]).strip())); name = re.sub(r"(?<![\w])([DL])'(?=\w)", lambda m: m[1].lower() + "'" if m.start() else m[0], re.sub(r'\b(Chu|Chr|Ehpad|Cmp|Msp|Pmi|Ghu|Ssr|Lbm)\b', lambda m: m[0].upper(), name))
        if kind == 'pharmacy' and 'pharm' not in fold(name): name = 'Pharmacie ' + name
        way = ways.get(l[8], title(l[8])); street = title(l[9]); street = re.sub(r"(?i)^(de la|des|du|de|la|le|les|d'|l')(?=\W|(?<=')\w)", lambda m: m[0].lower(), street)
        name = re.sub(r'\bST(E?)\b\.?', lambda m: 'St' + m[1].lower(), name)
        if not re.search(r'(?i)^hj\b|h[oô]p(ital)? de jour|\bhdj\b|cattp|psychiatrie.*(enfan|ado)', name): add(kind, name, at.get(l[1]), ' '.join(filter(None, (l[7], way, street))) if street else '', title(re.sub(r'^\d{5} | CEDEX.*$', '', l[15])))
    base = 'https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-annuaire-education/exports/csv?select=nom_etablissement,type_etablissement,adresse_1,nom_commune,latitude,longitude,etat,precision_localisation&delimiter=%3B'
    for r in csv.DictReader(io.StringIO(get(base).decode('utf-8-sig')), delimiter=';'):
        if r['type_etablissement'] not in ('Ecole', 'Collège', 'Lycée', 'EREA') or r['etat'] != 'OUVERT' or (r['nom_etablissement'] or '').startswith("Section d'enseignement") or r['precision_localisation'] not in ('Numéro de rue', 'PLAQUE_ADRESSE', 'BATIMENT', 'Parfaite', 'Correcte'): continue
        add('school', re.sub(r'(?i)^ecole\b', 'École', re.sub(r'\s+', ' ', r['nom_etablissement'] or '').strip()), spot(r['latitude'], r['longitude']), r['adresse_1'] or '', r['nom_commune'] or '')
    write(folder, 'fr-public', rows)


def ca_public(folder):
    import zipfile; rows, seen = [], set(); base = 'https://www150.statcan.gc.ca/n1/en/pub/'
    def table(path, code):
        with zipfile.ZipFile(io.BytesIO(get(base + path))) as z:
            name = max((i for i in z.infolist() if i.filename.lower().endswith('.csv')), key=lambda i: i.file_size); return [{k.lower(): '' if (v or '').strip() == '..' else (v or '').strip() for k, v in r.items() if k} for r in csv.DictReader(io.StringIO(z.read(name).decode(code)))]
    def add(kind, name, la, lo, address, town):
        name = re.sub(r'^(.*), (the)$', r'The \1', name, flags=re.I); name = re.sub(r"(?<=.\s)(De|Des|Du|La|Le|Les|Et|Of|And|The|À|Au|Aux)(?=\s)", lambda m: m[0].lower(), sign(name)); at = spot(la, lo)
        name = re.sub(r"\b(Clsc|Csss|Chsld|Chsgs|Ciusss|Cisss)\b", lambda m: m[0].upper(), re.sub(r"(?<=[\s-])([DL])'(?=\w)", lambda m: m[1].lower() + "'", name))
        if kind == 'library' and not re.search(r'(?i)librar|biblio|archiv|reading|learning', name): name = re.sub(r'(?i)\s*\bbranch$', '', name) + ' Library'
        if at and len(name) > 3 and not name[0] == '#' and (key := (fold(name), round(at[0], 3), round(at[1], 3))) not in seen: seen.add(key); rows.append(dict(name=name, kind=kind, lat=at[0], lon=at[1], address=title(address), town=title(town)))
    for r in table('37-26-0001/2022001/ODEF_v3.0.zip', 'utf-8-sig'):
        # Uzaktan ve evde eğitimin gidilecek yeri yoktur.
        if (p := re.match(r'POINT \((\S+) (\S+)\)', r['geometry'])) and not re.search(r'(?i)virtual|online|e-?learning|distance|home ?(school|learn|based|ed)|à distance|en ligne', r['facility_name']): add('school', r['facility_name'], p[2], p[1], r['streetaddress'], r['addresslocality'] or r['csdname'])
    street = lambda r: ' '.join(filter(None, (r['street_no'], r['street_name'])))
    # Çocuk, engelli ve sığınma evlerinin yeri herkese gösterilmez.
    hidden = re.compile(r"(?i)crjda|cpej|crdi|crdp|community support|group home|shelter|transition|refuge|foyer|youth|jeune|enfan|child|women|femme|safe ho|maternit|\bRTF\b")
    for r in table('13-26-0001/2020001/ODHF_v1.1.zip', 'cp1252'):
        kind, home, name = r['source_facility_type'], 'residential' in r['odhf_facility_type'].lower(), r['facility_name']
        # Adı yalnız adresi olan yer birilerinin evidir; türü yazmayan bakım evi de öyle sayılır.
        if re.match(r'\d+[\s,-]+\D', name) or home and not re.search(r'(?i)retire|long.?term|nursing|chsld|special care', kind): continue
        if not hidden.search(kind + ' ' + name) or r['odhf_facility_type'] == 'Hospitals': add('health', r['facility_name'], r['latitude'], r['longitude'], street(r), r['city'] or r['csdname'])
    kinds = {'library or archives': 'library', 'museum': 'sight', 'gallery': 'sight', 'heritage or historic site': 'sight', 'theatre/performance and concert hall': 'place', 'art or cultural centre': 'place'}
    for r in table('21-26-0001/2020001/ODCAF_V1.0.zip', 'cp1252'):
        if kind := kinds.get(r['odcaf_facility_type']): add(kind, r['facility_name'], r['latitude'], r['longitude'], street(r), r['city'] or r['csd_name'])
    write(folder, 'ca-public', rows)


SOURCES = {'fr-public': fr_public, 'us-library': us_library, 'us-school': us_school, 'ca-public': ca_public, 'us-plant': us_plant, 'ca-plant': ca_plant, 'es-madrid': es_madrid, 'us-chicago': us_chicago, 'atp': atp, 'fr-sirene': fr_sirene, 'no-register': no_register, 'gb-care': gb_care, 'us-food': us_food, 'nl-charge': nl_charge, 'ocm-charge': ocm_charge, 'gb-food': gb_food, 'us-bank': us_bank, 'us-store': us_store, 'us-charge': us_charge, 'de-charge': de_charge, 'fr-charge': fr_charge}
if __name__ == '__main__':
    if sys.argv[1] == 'list': print(json.dumps(list(SOURCES)))
    else: SOURCES[sys.argv[1]](sys.argv[2])
