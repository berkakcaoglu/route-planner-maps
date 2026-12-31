"""Bir OSM çıkarımındaki (.osm.pbf) yerleri, sokakları ve kapı numaralarını telefona inen karelere böler.

    python3 -I places.py <ülke kodu> <dosya.osm.pbf> <çıktı klasörü> [batı,güney,doğu,kuzey | <areas.json.gz>:<bölge>]

Kutu verilirse yalnız içindeki kareler, bölge verilirse yalnız o bölgenin kendi yerleri yazılır (bkz. regions.own): komşu bölgelerin dosyaları sınırda üst üste biner, her yer tek bir bölgeden gelir.
OSM dosyasının yanında `<ad>.overture.parquet` ve `<ad>.foursquare.parquet` varsa (bkz. overture.py, foursquare.py) oradaki yerler, `<ad>.lists/` varsa (bkz. listed.py) zincirlerin ve kurumların kendi listeleri de katılır.

Çıktı: <klasör>/places/<kare>-<bölge>.gz  0,25 derecelik kare: sıkıştırılmış SQLite, yalnız satırlar. Arama dizinini telefon kurar; dizinle birlikte inseydi iki buçuk kat büyük olurdu.
       <klasör>/known/<bölge>.json       herkesin bildiği yerler: uygulamanın içinde durur, haritası inmemişken de aranabilsin diye

Gerekenler: pip install osmium shapely duckdb
"""
import gzip, itertools, json, math, os, re, sqlite3, subprocess, sys, tempfile, time, unicodedata
from array import array
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import numpy as np, osmium, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import listed, nameless, overture, plug

# Kapı numarası sokağın önüne yazılan ülkeler: "1200 Fillmore St" / "Hauptstraße 12"
FIRST = {'us', 'ca', 'gb', 'ie', 'fr', 'lu', 'mt', 'gi', 'im', 'je', 'gg', 'mc'}
ROADS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street', 'pedestrian', 'service', 'footway', 'cycleway', 'steps', 'path'}
DRIVE = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street', 'service', 'road'} | {f'{k}_link' for k in ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')}
SHUT = {'no', 'private', 'permit'}
AREAS = {'city': 0, 'town': 0, 'village': 0, 'suburb': 1, 'quarter': 1, 'neighbourhood': 1, 'hamlet': 2}
# (etiket, değer) → uygulamadaki tür. Listede olmayan adlı yerler 'place', kent, köy ve mahalleler 'town' olur.
KINDS = {
    'groceries': [('shop', 'supermarket convenience greengrocer grocery butcher bakery deli cheese seafood')],
    'coffee': [('amenity', 'cafe'), ('shop', 'coffee tea')],
    'food': [('amenity', 'restaurant fast_food bar pub ice_cream food_court biergarten')],
    'fuel': [('amenity', 'fuel')],
    'charge': [('amenity', 'charging_station')],
    'pharmacy': [('amenity', 'pharmacy'), ('shop', 'chemist')],
    'health': [('amenity', 'hospital clinic doctors dentist veterinary'), ('healthcare', '*')],
    'post': [('amenity', 'post_office post_depot parcel_locker')],
    'bank': [('amenity', 'bank atm bureau_de_change')],
    'laundry': [('shop', 'dry_cleaning laundry tailor')],
    'hardware': [('shop', 'hardware doityourself paint electrical trade')],
    'garden': [('shop', 'garden_centre florist')],
    'library': [('amenity', 'library'), ('shop', 'books')],
    'school': [('amenity', 'school university college kindergarten')],
    'hotel': [('tourism', 'hotel hostel motel guest_house apartment')],
    'sight': [('tourism', 'attraction museum viewpoint gallery zoo aquarium theme_park artwork'), ('historic', '*')],
    'park': [('leisure', 'park garden nature_reserve playground dog_park')],
    'sport': [('leisure', 'sports_centre fitness_centre stadium swimming_pool pitch')],
    'transit': [('railway', 'station halt tram_stop'), ('aeroway', 'aerodrome terminal'), ('amenity', 'bus_station ferry_terminal')],
    'parking': [('amenity', 'parking')],
    'shop': [('shop', '*')],
    'office': [('office', '*'), ('craft', '*')],
}
LOOKUP = {(k, v): kind for kind, rules in reversed(list(KINDS.items())) for k, vs in rules for v in vs.split()}
NAMED = ('amenity', 'shop', 'tourism', 'leisure', 'office', 'craft', 'healthcare', 'historic', 'railway', 'aeroway')
# Yukarıdakilerden hiçbiri değilse bakılan etiketler. Listedeki değerler adı varsa girer, ötekiler yalnız ansiklopedide kaydı varsa.
OTHERS = {
    'building': ('sight', {'train_station': 'transit', 'school': 'school', 'university': 'school', 'college': 'school', 'kindergarten': 'school', 'dormitory': 'school', 'hospital': 'health', 'hotel': 'hotel', 'industrial': 'office',
                           'commercial': 'office', 'office': 'office', 'warehouse': 'office', 'public': 'office', 'government': 'office', 'civic': 'office', 'stadium': 'sport', 'sports_hall': 'sport', 'supermarket': 'groceries',
                           **dict.fromkeys(('church', 'chapel', 'cathedral', 'temple', 'synagogue', 'shrine', 'fire_station'), 'place'), **dict.fromkeys(('yes', 'apartments', 'residential', 'house', 'detached', 'mosque', 'retail'), 'place')}),
    'landuse': ('place', {'residential': 'place', 'cemetery': 'place', 'military': 'place', 'industrial': 'office', 'commercial': 'shop', 'retail': 'shop', 'recreation_ground': 'park', 'reservoir': 'park', 'forest': 'park', 'education': 'school', 'harbour': 'place', 'port': 'place',
                          **dict.fromkeys(('quarry', 'landfill', 'farmyard', 'garages', 'depot', 'aquaculture', 'allotments'), 'office')}),
    'man_made': ('sight', {'works': 'office', 'wastewater_plant': 'office', 'water_works': 'office', 'lighthouse': 'sight', 'observatory': 'sight', 'windmill': 'sight', 'watermill': 'sight', 'pier': 'place', 'bridge': 'place'}),
    'natural': ('park', dict.fromkeys('beach peak volcano water bay cape cave_entrance hot_spring spring geyser glacier wood arch'.split(), 'park')), 'boundary': (None, {'national_park': 'park', 'protected_area': 'park'}), 'place': ('place', {'square': 'place', 'island': 'park', 'islet': 'park'}),
    # Yolcunun, sürücünün ve teknik ekibin aradığı, dükkân olmayan yerler.
    'highway': (None, {'bus_stop': 'transit', 'services': 'place', 'rest_area': 'place', 'raceway': 'sport'}), 'waterway': (None, {'waterfall': 'park', 'dam': 'park', 'dock': 'place', 'boatyard': 'place'}), 'aerialway': (None, {'station': 'transit'}), 'mountain_pass': (None, {'yes': 'park'}),
    'emergency': (None, {'ambulance_station': 'health', 'assembly_point': 'place'}), 'power': (None, {'plant': 'office', 'substation': 'office'}), 'telecom': (None, {'data_center': 'office'}), 'barrier': (None, {'toll_booth': 'place', 'border_control': 'place'}), 'club': ('place', {}),
}
ONCE = {('highway', 'bus_stop'), ('barrier', 'toll_booth'), ('barrier', 'border_control'), ('waterway', 'dam'), ('man_made', 'pier'), ('man_made', 'bridge'), ('natural', 'spring'), ('emergency', 'assembly_point')}  # yolun iki yanındaki durak, yan yana gişeler: adı aynı olan en yakını yeter
QUIET = {('highway', 'bus_stop'), ('power', 'substation'), ('emergency', 'assembly_point'), ('man_made', 'pier'), ('man_made', 'bridge')} | {('natural', v) for v in ('peak', 'bay', 'cape', 'wood', 'water', 'spring')} | {('place', 'islet')}  # adı yazılınca bulunur; haritada adıyla durmaz, "istasyon" ya da "park" diye arayana önerilmez
YAYLA = re.compile(r'\b(yayla(si|lari)?|mesire (alani|yeri)|kampi)\b')
NOT_HOOD = re.compile(r'\b(Historic District|Mobile Home|Trailer Park|Housing|Apartments|Condominiums?|Subdivision|City of|Town of|Census|Industrial Park)\b')  # ABD'de mahalle diye işaretlenmiş, kimsenin mahalle demediği adlar
BLOCK = re.compile(r'(blok|block|bina|no)?[ .-]*[a-z]?[ .-]*\d{0,4}[ .-]*[a-z]?[ .-]*(blok|block|bina|binasi)?')  # "A Blok", "B-3": tek başına bir yer adı değildir
# Zincir dükkânların ansiklopedi kaydı şubenin değil markanındır; ünlü sayılmazlar.
PLAIN = {'groceries', 'coffee', 'food', 'fuel', 'charge', 'pharmacy', 'bank', 'laundry', 'hardware', 'garden', 'post', 'parking'}
BASE = {'city': 9, 'town': 7, 'suburb': 3, 'quarter': 3, 'village': 1, 'neighbourhood': 1, 'hamlet': 0}
ALSO = ('alt_name', 'official_name', 'short_name', 'old_name', 'loc_name', 'int_name', 'name:tr', 'name:en', 'iata')
# Adında yazmasa da böyle aranır: "Ankara Garı", "Efes Antik Kenti". Türkçe ekli yazılır; ekli sözcük eksiz aramada da bulunur.
CALLED = [('railway', 'station', '{} Garı|{} Tren İstasyonu|{} Train Station'), ('railway', 'tram_stop', '{} Tramvay Durağı|{} Tram Stop'), ('amenity', 'bus_station', '{} Otogarı|{} Bus Station'), ('highway', 'bus_stop', '{} Durağı|{} Bus Stop'), ('highway', 'services', '{} Dinlenme Tesisi|{} Rest Area'), ('highway', 'rest_area', '{} Dinlenme Tesisi|{} Rest Area'),
          ('amenity', 'ferry_terminal', '{} Feribot İskelesi|{} Vapur İskelesi|{} Ferry Terminal'), ('aeroway', 'aerodrome', '{} Havalimanı|{} Havaalanı|{} Airport'), ('historic', 'archaeological_site', '{} Antik Kenti|{} Ancient City'), ('shop', 'mall', '{} AVM|{} Mall')]
BASES, COACH, LOCAL = re.compile(r'\b(us|ussu|uss?un?un?|komutanligi|askeri|air base|air force)\b'), re.compile(r'otogar|terminal|sehirler ?arasi|garaj|coach'), re.compile(r'dolmus|minibus|peron|hareket|aktarma|servis|durag?k?i?\b')
# Haritaya şaka ya da hakaret diye yazılmış adlar alınmaz.
# Sığınma evinin ve devlet korumasındaki çocukların kaldığı yerin adresi gizlidir; açık listelere düşmüşse de haritaya konmaz.
JUNK = re.compile(r"(asd|qwe)+\w{0,3}|deneme|xxx+|.*(isletmelere hayir|gotunde|yetistirme yurdu|cocuk evleri|sevgi evleri|cocuk esirgeme|siginma ?evi|kadin konuk ?evi|frauenhaus|wom[ae]n.?s? shelter|battered wom[ae]n|domestic violence|violence conjugale|violencia de genero|centro antiviolenza).*")
# Tabelasında yalnız markası yazan yerler: şarj istasyonu, benzinlik, bankamatik. Haritada adları boş, markaları doludur.
SIGN = {('amenity', v) for v in 'fuel charging_station bank atm post_office car_rental pharmacy fast_food cafe restaurant parcel_locker cinema'.split()} | {('shop', v) for v in 'supermarket convenience bakery car car_repair chemist clothes electronics mobile_phone hardware doityourself furniture beauty department_store variety_store'.split()}
def signed(tags):
    if any((k, tags.get(k)) in SIGN for k in ('amenity', 'shop')):
        name = (tags.get('brand') or tags.get('network') or tags.get('operator') or '').split(';')[0].strip()
        if 1 < len(name) <= 48: return name + (' ATM' if tags.get('amenity') == 'atm' and 'atm' not in name.lower() else '')
    return None


FOLD = str.maketrans({'ı': 'i', 'İ': 'i', 'ß': 'ss', 'ø': 'o', 'Ø': 'o', 'æ': 'ae', 'Æ': 'ae', 'œ': 'oe', 'Œ': 'oe', 'ł': 'l', 'Ł': 'l', 'đ': 'd', 'Đ': 'd', 'ð': 'd', 'Ð': 'd', 'þ': 'th', 'Þ': 'th', 'ħ': 'h', 'Ħ': 'h', '’': "'"})


def fold(s):
    """Aramada büyük/küçük harf ve aksan farkını siler. src/data/places.ts içindeki `fold` ile aynı kalmalı."""
    s = unicodedata.normalize('NFD', s.translate(FOLD)).lower()
    return ''.join(c for c in s if not unicodedata.combining(c))


def foreign(text):
    """Telefondaki SQLite dizini (unicode61) yalnız Latin harflerinin aksanını atar; bu metnin sadesi ayrıca yazılmalı mı?"""
    return any(len(d := unicodedata.normalize('NFD', c)) > 1 and ord(d[0]) > 127 for c in text if ord(c) > 879)


def letters(lines):
    """Karede geçen, düz harfe elle çevrilen harfler; dizin kurulurken yalnız bunlar aranır."""
    seen = set().union(*(set(f'{r[1]}{r[2]}{r[9] or ""}') for r in lines)); return ''.join(chr(c) for c in FOLD if chr(c) in seen and chr(c) != '’')


# Adreslerde kısa yazılan sokak türleri: "Atatürk Cad." ile "Atatürk Caddesi" aynı sokaktır.
SHORT = {'cad': 'caddesi', 'cd': 'caddesi', 'cadde': 'caddesi', 'sok': 'sokak', 'sk': 'sokak', 'sokagi': 'sokak', 'blv': 'bulvari', 'bulv': 'bulvari', 'bul': 'bulvari', 'bulvar': 'bulvari', 'mah': 'mahallesi', 'mh': 'mahallesi',
         'st': 'street', 'ave': 'avenue', 'av': 'avenue', 'blvd': 'boulevard', 'bd': 'boulevard', 'rd': 'road', 'dr': 'drive', 'ln': 'lane', 'ct': 'court', 'pl': 'place', 'sq': 'square', 'hwy': 'highway', 'pkwy': 'parkway', 'ter': 'terrace', 'str': 'strasse'}


def spoken(street):
    """Sokak adının ya da adresin sözcükleri, kısaltmaları açılmış."""
    return [SHORT.get(w, re.sub('(?<=...)str$', 'strasse', w)) for w in re.sub(r'[^a-z0-9]+', ' ', fold(street)).split()]


def plain(street): return ''.join(spoken(street))  # "Yeni Halıcı" ile "Yenihalıcı" da aynıdır


def kind_of(tags):
    for key in NAMED:
        value = tags.get(key)
        if value:
            kind = LOOKUP.get((key, value)) or LOOKUP.get((key, '*'))
            if kind: return kind
            if key in ('amenity', 'tourism', 'leisure'): return 'place'
    known = 'wikidata' in tags or 'wikipedia' in tags
    for key, (other, values) in OTHERS.items():
        value = tags.get(key)
        if key == 'place' and value not in ('square', 'island', 'islet', 'locality'): continue
        if key == 'club' and value and value != 'no': return 'place'
        if value and (kind := values.get(value) or (other if known else None)): return None if key == 'building' and not known and BLOCK.fullmatch(fold(tags['name'])) else kind
    return None


def fame(tags, kind=None):
    """Yerin ne kadar bilindiği, 0–9: ansiklopedi kaydı ve kaç dilde adı olduğu. Aynı adlı yerlerden hangisinin arandığını bu belirler."""
    names = math.log2(1 + sum(k.k.startswith('name:') for k in tags)); known = 'wikidata' in tags or 'wikipedia' in tags
    if kind is None:
        base = BASE[tags['place']]; return base if base > 5 else base + (known and tags['place'] != 'village') + min(3, round(names / 1.5))
    if kind in PLAIN or (kind == 'shop' and tags.get('shop') != 'mall'): return 0
    hub = 4 if tags.get('aeroway') == 'aerodrome' and 'iata' in tags and 'military' not in tags else tags.get('amenity') in ('hospital', 'university', 'bus_station', 'ferry_terminal', 'townhall', 'courthouse') or tags.get('railway') == 'station' or tags.get('shop') == 'mall'
    return max(int(hub), min(8, (2 if known else -1) + round(names)))


MALL = re.compile(r'\b(alisveris(( ve)? yasam)? merkezi|avm|shopping (center|centre|mall)|mall)\b')
def mall(name):
    """Alışveriş merkezinin öteki yazılışları: "VEGA Alışveriş Merkezi" → vega avm."""
    me = fold(name).strip(); bare = re.sub(r'\s+', ' ', MALL.sub('', me)).strip()
    return '|'.join(n for n in (f'{bare} avm', f'{bare} alisveris merkezi', f'{bare} mall') if n != me) if bare and bare != me and MALL.search(me) else ''


def called(tags, name, famous):
    """Yerin öteki adları, sadeleştirilmiş ve | ile ayrılmış."""
    out = [n for key in ALSO for n in (tags.get(key) or '').split(';')]
    for key, value, forms in CALLED:
        if tags.get(key) != value: continue
        if value == 'aerodrome' and ('military' in tags or BASES.search(fold(name))): continue  # yolcu hava üssüne gitmez
        if value == 'bus_station' and (LOCAL.search(fold(name)) or not COACH.search(fold(name))): forms = '{} Bus Station'  # otogar, şehirlerarası terminaldir; dolmuş durağı değil
        if value == 'station' and 'subway' in (tags.get('station'), 'subway' if tags.get('subway') == 'yes' else None): forms = '{} Metro İstasyonu|{} Subway Station'
        out += [f.format(name) for f in forms.split('|')]
    if tags.get('shop') == 'mall' and mall(name): out = [n for n in out if not n.startswith(name)] + mall(name).split('|')
    # Kimse "uluslararası" ya da parantez içini yazmaz: "Esenboğa Uluslararası Havalimanı", "Antalya Havalimanı (AYT)".
    if tags.get('aeroway') == 'aerodrome': out.append(re.sub(r'\s*\b(uluslararası|Uluslararası|International)\b', '', name))
    out.append(re.sub(r'\s*\([^)]*\)', '', name))
    me = fold(name).strip(); words = re.findall(r'[^\W_]+', me)
    if famous > 1 and 2 <= len(words) <= 3: out.append(''.join(words))  # "Kapalı Çarşı" bitişik de yazılır
    return '|'.join(n for n in dict.fromkeys(fold(n).strip().replace('|', ' ') for n in out) if n and n != me)


EARTH = 6378137.0
FAMOUS = 4  # bu ünden başlayarak yer, haritası inmeden de aranır
def flat(la, lo): return math.radians(lo) * EARTH, math.log(math.tan(math.pi / 4 + math.radians(la) / 2)) * EARTH
def round_again(x, y): return np.degrees(2 * np.arctan(np.exp(y / EARTH)) - np.pi / 2), np.degrees(x / EARTH)


class Roads:
    """Araçla girilen yolların çizgileri. Bir adresin kapısını kendi sokağının üstünde bulmak için kullanılır."""
    flat = staticmethod(flat)
    def __init__(self): self.xy, self.ends, self.names, self.called = array('d'), array('q', [0]), [], {}
    def add(self, name, pts):
        for p in pts: self.xy.extend(flat(*p))
        self.ends.append(len(self.xy) // 2); self.names.append(plain(name) if name else '')
        if name: self.called.setdefault(self.names[-1], name)
    def build(self):
        xy = np.frombuffer(self.xy).reshape(-1, 2); ends = np.frombuffer(self.ends, dtype=np.int64); owner = np.repeat(np.arange(len(self.names)), np.diff(ends))
        self.lines = shapely.linestrings(xy, indices=owner); self.tree = shapely.STRtree(self.lines); self.by = defaultdict(list)
        for i, n in enumerate(self.names):
            if n: self.by[n].append(i)

    def front(self, at, parks, reach=300):
        """Terminalin yolcu tarafındaki yol. Pist tarafında da servis yolu olur; otopark hep yolcu tarafındadır, ona yakın olan yol seçilir."""
        grow = 1 / math.cos(math.radians(at[0])); me = shapely.Point(flat(*at)); near = self.lines[self.tree.query(me, 'dwithin', distance=reach * grow)]
        if not len(near): return None
        spots = shapely.line_interpolate_point(near, shapely.line_locate_point(near, me)); cost = shapely.distance(spots, me)
        if len(parks): cost = cost + 0.7 * np.min(shapely.distance(spots[:, None], parks[None, :]), axis=1)
        best = spots[int(np.argmin(cost))]; la, lo = round_again(shapely.get_x(best), shapely.get_y(best)); return float(la), float(lo)

    def gates(self, spots, reach=100, step=150_000):
        """spots: [(sokak adı, enlem, boylam)], sırayla. En yakın yol zaten o sokaksa ya da sokak yakında yoksa None, değilse sokağın üstündeki nokta. Milyonlarca kapı olabilir; parça parça bakılır."""
        out, spots = [], iter(spots)
        while some := list(itertools.islice(spots, step)): out += self.gates_of(some, reach)
        return out

    def gates_of(self, spots, reach):
        out = [None] * len(spots)
        if not len(spots): return out
        pts = shapely.points([flat(la, lo) for _, la, lo in spots]); grow = np.array([1 / math.cos(math.radians(la)) for _, la, _ in spots]); first = [('', math.inf)] * len(spots)
        (who, road), dist = self.tree.query_nearest(pts, max_distance=reach * grow.max(), return_distance=True, all_matches=True)
        near = defaultdict(set)
        for i, r, d in zip(who.tolist(), road.tolist(), dist.tolist()): near[i].add(self.names[r]); first[i] = ('', d / grow[i])
        groups = defaultdict(list)
        for i, (street, _, _) in enumerate(spots):
            # "Ebusuud Caddesi, No:33, Fatih" gibi yazılmış adreste sokağın adı parçalardan biridir.
            name = next((n for n in map(plain, [street, *re.split('[,;/]', street)]) if n in self.by), None)
            if name and name not in near[i]: groups[name].append(i)
        for name, who in groups.items():
            mine = self.lines[self.by[name]]; at = pts[who]; (a, b), d = shapely.STRtree(mine).query_nearest(at, max_distance=reach * grow.max(), return_distance=True, all_matches=False)
            for k, r, d in zip(a.tolist(), b.tolist(), d.tolist()):
                i, d = who[k], d / grow[who[k]]
                # En yakındaki yol adsızsa (otopark, site içi yol) orası da doğru olabilir: sokak belirgin biçimde uzaksa bırakılır.
                if d > reach or (near[i] == {''} and d > first[i][1] + 25): continue
                line, long = mine[r], shapely.length(mine[r]); edge = min(8 * grow[i], long / 2); s = min(max(shapely.line_locate_point(line, at[k]), edge), long - edge)  # köşeye değil sokağın içine
                p = shapely.line_interpolate_point(line, s); la, lo = round_again(shapely.get_x(p), shapely.get_y(p)); out[i] = (float(la), float(lo))
        return out


def pack_gate(at, gate):
    """Kapı noktası, yerin kendisine göre: iki 16 bitlik fark, milyonda bir derece."""
    if not gate: return None
    a, b = (round((g - p) * 1e6) + 32768 for g, p in zip(gate, at))
    return a << 16 | b if 0 <= a < 65536 and 0 <= b < 65536 else None


def ring(area):
    """Çok parçalı alanın en büyük parçası."""
    rings = [[(n.lat, n.lon) for n in r] for r in area.outer_rings()]
    return max(rings, key=len) if rings else []


def read(pbf):
    places, streets, houses, areas, cities, roads, named, terminals, parks, malls, blanks, marks, twins = [], defaultdict(list), [], [], [], Roads(), Roads(), [], [], [], [], {}, defaultdict(list)  # `marks`: Wikidata numarası → (ad, enlem, boylam), yer sayılmadıysa adı None; `named`: yaya sokakları dahil adı olan bütün yollar
    some = osmium.filter.KeyFilter(*NAMED, 'building', 'natural', 'boundary', 'landuse', 'man_made'); keys = osmium.filter.KeyFilter(*NAMED, *OTHERS, 'highway', 'addr:housenumber')
    for o in osmium.FileProcessor(pbf).with_areas(osmium.filter.KeyFilter('name'), some, osmium.filter.TagFilter(('type', 'multipolygon'), ('boundary', 'national_park'), ('boundary', 'protected_area'))).with_filter(keys):
        # Üniversite, AVM, havalimanı gibi parçalı alanlar ilişki olarak çizilir; düz alanlar zaten yol olarak gelir.
        if o.is_relation() or (o.is_area() and o.from_way()): continue
        t = o.tags; name = t.get('name') or signed(t)
        if plug.shut(t, fold): continue
        if name and JUNK.fullmatch(fold(name)): name = None  # yolun kendisi kalır, adı söylenmez
        if o.is_way() and (way := t.get('highway')):
            pts = [(n.lat, n.lon) for n in o.nodes if n.location.valid()]
            if way in DRIVE and len(pts) > 1 and not (SHUT & {t.get('access'), t.get('vehicle'), t.get('motor_vehicle')}): roads.add(name, pts)
            if name and way in ROADS and pts: streets[name].append(pts[len(pts) // 2])
            if name and len(pts) > 1: named.add(name, pts)
            if name and pts and (kind := OTHERS['highway'][1].get(way)): at = tuple(sum(v) / len(pts) for v in zip(*pts)); famous = fame(t, kind); places.append((kind, name, '|', *at, famous, called(t, name, famous), None))
            if not name and way in ('services', 'rest_area') and pts and (blank := nameless.what(t)): blanks.append((blank, *(sum(v) / len(pts) for v in zip(*pts)), '|', 0))
            continue
        shape = ring(o) if o.is_area() else [(n.lat, n.lon) for n in o.nodes if n.location.valid()] if o.is_way() else [(o.lat, o.lon)] if o.location.valid() else []
        if not shape: continue
        at = sum(p[0] for p in shape) / len(shape), sum(p[1] for p in shape) / len(shape)
        if t.get('amenity') == 'parking': parks.append(at)
        if t.get('shop') == 'mall': malls.append(shapely.Polygon([flat(*p) for p in shape]) if len(shape) > 3 else shapely.Point(flat(*at)).buffer(90))
        if t.get('aeroway') == 'terminal': terminals.append((fold(name or ''), at, max(math.dist(p, q) for p in shape for q in shape[::4])))
        if entry := t.get('wikidata'): marks.setdefault(entry, (None, *at))
        if name and o.is_node() and t.get('place') in AREAS:
            areas.append((AREAS[t['place']], name, *at, fame(t), called(t, name, 0)))
            if t['place'] == 'city': cities.append((name, *at))
            continue
        number, street = t.get('addr:housenumber'), t.get('addr:street') or t.get('addr:place')
        if number and street:  # "124,126,128" → üç ayrı kapı
            houses.extend((street, n.strip(), *at) for n in re.split('[,;]', number) if 0 < len(n.strip()) <= 12)
        if not name and (blank := nameless.what(t)) and nameless.wide(blank, shape): blanks.append((blank, *at, f'{street}|{number or ""}' if street else '|', 0))
        kind = name and plug.kind(kind_of(t) or ('park' if t.get('place') == 'locality' and YAYLA.search(fold(name)) else None), fold(name))
        if kind and entry: marks[entry] = name, *at
        if kind and any(t.get(k) == v for k, v in ONCE):
            if not re.search(r'[^\W\d_]{3}', name) or any(math.hypot(p[0] - at[0], (p[1] - at[1]) * math.cos(math.radians(at[0]))) * 111195 < 300 for p in twins[fold(name)]): continue
            twins[fold(name)].append(at)
        if kind and not number and t.get('man_made') == 'bridge' and any(abs(p[0] - at[0]) + abs(p[1] - at[1]) < .02 for p in streets.get(name, ())): continue  # köprünün yolu zaten aynı adla sokaklarda
        if kind: famous = fame(t, kind) or -any(t.get(k) == v for k, v in QUIET); places.append((kind, name, f'{street}|{number or ""}' if street else '|', *at, famous, called(t, name, famous), t.get('aeroway')))
    return places, streets, houses, areas, cities, roads, named, terminals, parks, malls, blanks, marks


class Nearest:
    """Noktaya en yakın yerleşim adı; ızgarayla hızlandırılmış."""
    def __init__(self, items, size=.05):
        self.size, self.grid = size, defaultdict(list)
        for name, la, lo in items: self.grid[self.key(la, lo)].append((name, la, lo))
    def key(self, la, lo): return int(la // self.size), int(lo // self.size)
    def find(self, la, lo, reach=4):
        a, b = self.key(la, lo); k = math.cos(math.radians(la)); best, dist = '', 1e9
        for r in range(reach + 1):
            for i in range(a - r, a + r + 1):
                for j in range(b - r, b + r + 1):
                    if max(abs(i - a), abs(j - b)) != r: continue
                    for name, x, y in self.grid.get((i, j), ()):
                        d = (x - la) ** 2 + ((y - lo) * k) ** 2
                        if d < dist: best, dist = name, d
            if best and r >= 1: break
        return best


class Regions:
    """İl ya da eyalet sınırları (`levels` 6: Türkiye'de ilçe). Kesilmiş haritalarda sınır tamamlanmaz; o zaman boş döner. Birkaç düzey verilirse nokta, en ince sınırın adını alır."""
    def __init__(self, pbf, *levels):
        some = osmium.filter.TagFilter(*(('admin_level', l) for l in levels or '4')); wkb, found = osmium.geom.WKBFactory(), []
        for o in osmium.FileProcessor(pbf).with_areas(some).with_filter(some):
            if not o.is_area() or o.tags.get('boundary') != 'administrative' or not o.tags.get('name'): continue
            try: found.append((o.tags['admin_level'], o.tags['name'], shapely.from_wkb(wkb.create_multipolygon(o))))
            except RuntimeError: continue
        found.sort(key=lambda f: f[0]); self.levels, self.names, self.shapes = [f[0] for f in found], [f[1] for f in found], [f[2] for f in found]
    def only(self, level):
        """Yalnız bir düzeyin sınırları."""
        out = object.__new__(Regions); some = [i for i, l in enumerate(self.levels) if l == level]; out.levels, out.names, out.shapes = ([v[i] for i in some] for v in (self.levels, self.names, self.shapes)); return out
    def find(self, la, lo):
        """Bütün noktaların ili, tek seferde."""
        out = np.full(len(la), '', dtype=object)
        for shape, name in zip(self.shapes, self.names):
            w, s, e, n = shape.bounds; near = np.flatnonzero((lo >= w) & (lo <= e) & (la >= s) & (la <= n)); shapely.prepare(shape); out[near[shapely.contains_xy(shape, lo[near], la[near])]] = name
        return out


STEP, FINE = .25, 100000  # karenin kenarı; karenin içindeki yer, derecenin yüz binde biriyle yazılır (en çok 55 cm oynar)
def square(la, lo):
    """Yerin karesi. Valhalla'nın en ince karolarıyla aynı ızgara, aynı numara."""
    return int((la + 90) / STEP) * 1440 + int((lo + 180) / STEP)
def middle(sq): return sq // 1440 * STEP - 90 + STEP / 2, sq % 1440 * STEP - 180 + STEP / 2


# Adın başında durup ayırt etmeyen sözcükler: "Cafe Hidden Back" diye kayıtlı yer "hiddenback" diye de aranır.
LEAD = {'cafe', 'kafe', 'coffee', 'restaurant', 'restoran', 'lokanta', 'bar', 'hotel', 'otel', 'the', 'ozel', 'tarihi', 'la', 'le', 'el', 'il'}
def tight(names):
    """Adların bitişik yazılışı: "Hidden Back" → "hiddenback". Tek sözcüklü ad zaten öyledir."""
    out = []
    for n in names:
        words = re.findall(r'[^\W_]+', n)
        if len(words) > 1: out.append(''.join(words)[:48])
        while len(words) > 2 and words[0] in LEAD: words = words[1:]; out.append(''.join(words)[:48])
    return ' '.join(dict.fromkeys(out))


# Yerin altında yazan ikinci ad: Türkiye'de il; ötekilerde belediye, o da semtle aynıysa ili (ABD'de eyalet, Fransa'da departman). Listede olmayan ülkede dördüncü düzey ildir.
UPPER = {'fr': '6', 'it': '6', 'es': '6', 'gb': '6', 'ie': '6', 'be': '6', 'fi': '6', 'cz': '6', 'hu': '6', 'hr': '6', 'pt': '6', 'gr': '5', 'rs': '6', 'lt': '4', 'lv': '5', 'ee': '6'}


def write_places(pbf, out, country, extra=None, more=None, only=None, lists=None, region=None, registers=None):
    """only: (batı, güney, doğu, kuzey) ya da bölgenin kendi alanı (regions.Area)."""
    turkish, mark, own_area = country == 'tr', '<' if country in FIRST else '', only if callable(only) else None; region = region or country; start = time.time(); say = lambda *a: print(f'[{time.time() - start:5.0f} sn]', *a, flush=True)
    places, streets, houses, areas, cities, roads, named, terminals, parks, malls, blanks, marks = read(pbf); say('okundu', len(places), 'yer', len(houses), 'kapı'); roads.build()
    if turkish: regions, districts = Regions(pbf), Regions(pbf, '6')
    else: every = Regions(pbf, '4', '5', '6', '7', '8'); regions, districts = every.only(UPPER.get(country, '4')), every
    if own_area:
        # Komşu bölgeyle ortak şeritte her şeyin tek sahibi olsun; sınırı geçen sokak iki yanda da kendi parçasıyla yazılır.
        def mine_of(items, la, lo): keep = own_area(np.fromiter((la(x) for x in items), float, len(items)), np.fromiter((lo(x) for x in items), float, len(items))) if items else (); return [x for x, k in zip(items, keep) if k]
        flat_streets = mine_of([(name, *p) for name, pts in streets.items() for p in pts], lambda x: x[1], lambda x: x[2]); streets = defaultdict(list); [streets[name].append((la, lo)) for name, la, lo in flat_streets]
        houses = mine_of(houses, lambda x: x[2], lambda x: x[3]); places = mine_of(places, lambda x: x[3], lambda x: x[4]); blanks = mine_of(blanks, lambda x: x[1], lambda x: x[2])
    town = Nearest([a[1:4] for a in areas if a[0] == 0], .1); hood = Nearest([a[1:4] for a in areas if a[0] < 2 and not NOT_HOOD.search(a[1])]); city = Nearest(cities, .5); rows, ids = [], {}
    # Her satır: tür, ad, "sokak|numara", semt, enlem, boylam, ün, öteki adlar

    def street(name, la, lo):
        key = (plain(name) or name, town.find(la, lo))  # "Hürriyet Sokak" ile "Hürriyet Sokağı" aynı sokaktır
        if key not in ids: ids[key] = len(rows); rows.append(('street', name, '|', key[1], la, lo, 0, ''))
        return ids[key]

    for name, pts in streets.items():
        groups = defaultdict(list)
        for p in pts: groups[town.find(*p)].append(p)
        for group in groups.values(): street(name, *group[len(group) // 2])
    doors = {}
    for name, number, la, lo in houses: doors.setdefault((street(name, la, lo), number), (la, lo))
    if not (lists and os.path.isdir(lists)): del houses  # milyonlarca olabilir
    seen = set()
    # Kent, ilçe, mahalle ve köy adları da aranır. Aynı adda çok yer olduğu için altında ili (mahallede en yakın ilçe de) yazar.
    # Komşu bölgenin yerleşimleri semt adı bulmaya yarar ama yazılmaz.
    away = set(); near_by = own_area(np.array([a[2] for a in areas]), np.array([a[3] for a in areas])) if own_area and areas else [True] * len(areas)
    for (level, name, la, lo, famous, also), here in zip(areas, near_by):
        if not here: away.add(len(rows))
        seen.add((name, round(la, 3), round(lo, 3), False)); rows.append(('town', name, '|', '' if level == 0 else town.find(la, lo), la, lo, famous, also))
    known, gates = len(rows), {}
    flats = shapely.points([flat(*p) for p in parks]) if parks else np.array([])
    ports = [t for t in terminals if not re.search('kargo|cargo|askeri|military|vip|eski|general', t[0])]
    wd = {(name, la, lo): q for q, (name, la, lo) in marks.items() if name}; numbered = dict.fromkeys(wd.values()); spotted = {q: (la, lo) for q, (name, la, lo) in marks.items() if not name}
    for kind, name, address, la, lo, famous, also, air in sorted(places, key=lambda p: -p[5]):  # aynı yer iki kez çizildiyse bilineni kalır
        key = (name, round(la, 3), round(lo, 3), kind == 'charge')
        if key in seen: continue
        seen.add(key)
        if q := wd.get((name, la, lo)): numbered[q] = len(rows)
        if air in ('aerodrome', 'terminal'):
            # Alanın ortası pisttir; yolcu terminale gider.
            k = math.cos(math.radians(la)); near = [t for t in ports if math.hypot(t[1][0] - la, (t[1][1] - lo) * k) * 111.32 < 3.5] if air == 'aerodrome' else []
            if near: la, lo = max(near, key=lambda t: t[2])[1]
            if near or air == 'terminal': gates[len(rows)] = roads.front((la, lo), flats[shapely.dwithin(flats, shapely.Point(flat(la, lo)), 1500 / k)] if len(flats) else flats)
        rows.append((kind, name, address, hood.find(la, lo), la, lo, famous, also))

    told, gone = {}, set(away)  # adresinde yazan kent; il sınırı bilinmiyorsa kullanılır
    if extra and os.path.exists(extra):
        # İşletmelerin çoğu OSM'de yok. Aynı yer iki kez çıkmasın diye önce haritadakiler tanıtılır.
        have = overture.Known(fold); [have.add(r[1], r[0], r[4], r[5], r[3], i, r[6]) for i, r in enumerate(rows) if r[0] != 'street']
        named.build(); town_doors = defaultdict(list)
        def door(street, number, la, lo, reach):
            near = min(((math.hypot(a - la, (o - lo) * math.cos(math.radians(la))), (a, o)) for a, o in town_doors.get((street, number), ())), default=None)
            return near[1] if near and near[0] * 111195 < reach else None
        some = [(r[4], r[5]) for r in rows]; b = osmium.io.Reader(pbf).header().box()  # kesilmiş haritanın kenarından taşan yolların ucunda yol ağı yoktur
        box = own_area.shape.bounds if own_area else (b.bottom_left.lon, b.bottom_left.lat, b.top_right.lon, b.top_right.lat) if b.valid() else (min(p[1] for p in some), min(p[0] for p in some), max(p[1] for p in some), max(p[0] for p in some))
        types = set(SHORT.values()) | set(SHORT) | {'sokak', 'yolu', 'mevkii', 'merkez', 'turkiye'} | {plain(a[1]) for a in areas}
        spots = defaultdict(list); own = [i for i, r in enumerate(rows) if r[0] != 'street' and r[6] != -1]; count = overture.Count(); chains = None
        ready = overture.gather(extra, box, named, fold, spoken, types, JUNK, count, overture.near_countries(country), say, more if more and os.path.exists(more) else None, own_area, {'turkiye', 'turkey', *map(fold, regions.names)} if turkish else ()); say('kaynaklar', dict(count)); wanted = {(c[0], c[2]) for c in ready[1] if c and c[2]}; street_of = lru_cache(1 << 18)(lambda s: plain(rows[s][1]))
        for (s, number), spot in doors.items():
            if (key := (street_of(s), number.upper())) in wanted: town_doors[key].append(spot)
        hall = shapely.STRtree([m.buffer(40) for m in malls]) if malls else None; in_mall = lambda la, lo: hall is not None and len(hall.query(shapely.Point(flat(la, lo)), 'intersects')) > 0
        def also_called(i, names, street_name='', number=''):
            """Aynı yerin öteki kaynaktaki adı da aranır; adresi yoksa oradan alınır."""
            kind, me, address, near, la, lo, famous, also = rows[i]; have_names = [n for n in also.split('|') if n]
            for other in names:
                if other and len(have_names) < 6 and re.sub(r'[^a-z0-9]', '', other) not in {re.sub(r'[^a-z0-9]', '', n) for n in (fold(me), *have_names)}: have_names.append(other)
            rows[i] = (kind, me, f'{named.called.get(street_name, street_name)}|{number}' if street_name and address == '|' and kind != 'town' else address, near, la, lo, famous, '|'.join(have_names))
        if lists and os.path.isdir(lists):
            # Zincirlerin ve kurumların kendi listeleri, öteki kaynaklardan önce gelir.
            have.next = len(rows); new, met, chains = listed.place(lists, box, named, regions, districts, spoken, overture.windows, types, fold, overture.Doors(named, spoken, types), houses, *ready, [a[1:4] for a in areas if a[0] < 2], have, say)
            for kind, name, street_name, number, la, lo, level, locality, also in new: told[len(rows)] = locality; rows.append((kind, name, f'{named.called.get(street_name, street_name)}|{number}' if street_name else '|', hood.find(la, lo), la, lo, level, '|'.join(dict.fromkeys([*also, *filter(None, [mall(name) if kind == 'shop' else ''])]))))
            for ref, name, street_name, number, also in met: also_called(ref, [fold(name).strip(), *also], street_name, number)
        def seek(address, town, la, lo, c):
            """İğnesi kent ortasına atılmış yerin yazılı adresindeki kapı (enlem, boylam, sokak, numara) ya da None: iğnenin 12 km çevresinde o sokağın o numarası tekse orası; Türkiye'de ilçesiyle birlikte adres bulucuya sorulur.
            Bu kayıtların yazılı adresi de çoğu kez yanlıştır: yalnız kapısı bilinenler (A, D, I) öteki az emin kayıtlar kadar doğru çıktı (Bursa'da ölçüldü), sokağın ortası (C) ve ara kapılar (B) alınmaz."""
            if chains:
                got = chains.look(address, town); return (*got[1:3], got[3], got[4]) if got and got[0] in 'ADI' and overture.metres((la, lo), got[1:3]) < 30000 else None
            spots = [p for p in town_doors.get((c[0], c[2]), ()) if overture.metres(p, (la, lo)) < 12000] if c and c[2] else []
            return (*spots[0], c[0], c[2]) if spots and all(overture.metres(p, spots[0]) < 150 for p in spots) else None
        log = open(os.environ['OVERTURE_LOG'], 'w', encoding='utf8') if os.environ.get('OVERTURE_LOG') else None; trace = log and (lambda *what: log.write(repr(what) + '\n'))  # her kaydın neden alındığının ya da atıldığının dökümü
        fresh, merged, models = overture.places(extra, box, named, have, door, fold, spoken, types, JUNK, say=say, trace=trace, ready=ready, regions=regions, rows=[(rows[i][0], rows[i][1], *rows[i][4:]) for i in own], chains=chains, halls=in_mall, seek=seek); first = len(rows); gone = away | {own[i] for i in models}
        for kind, name, street_name, number, la, lo, level, locality in fresh:
            if level == 0 and re.match(r'\d', number): spots[street_name, number].append((la, lo))
            told[len(rows)] = locality; rows.append((kind, name, f'{named.called[street_name]}|{number}' if street_name else '|', hood.find(la, lo), la, lo, level, mall(name) if kind == 'shop' else ''))
        for ref, name, street_name, number in merged: also_called(ref if ref >= 0 else first - 1 - ref, [fold(name).strip().replace('|', ' ')], street_name, number)

        if registers and os.path.isdir(registers):
            # Devletlerin ülke çapındaki listeleri en son gelir: yalnız hâlâ eksik olanları ekler, birleşmiş bankaların adını yeniler.
            import official
            def doors_of(keys):
                found = defaultdict(list)
                for (street_id, number), spot in doors.items():
                    if (key := (street_of(street_id), number.upper())) in keys: found[key].append(spot)
                for key in keys & spots.keys(): found[key] += spots[key]
                return found
            new, renamed = official.place(registers, box, own_area, rows, gone, have, overture.Doors(named, spoken, types), doors_of, country in FIRST, fold, say)
            for i, name in renamed.items(): old = rows[i]; rows[i] = (old[0], name, *old[2:7], '|'.join(dict.fromkeys(filter(None, [fold(old[1]), *old[7].split('|')]))))
            for kind, name, street_name, number, la, lo, level, locality, also in new: told[len(rows)] = locality; rows.append((kind, name, f'{named.called[street_name]}|{number}' if street_name else '|', hood.find(la, lo), la, lo, level, '|'.join(also)))

            # Bilinen gezi yerleri ve sanayi tesisleri: Wikidata ve devletlerin tesis kütükleri.
            import sights
            new, names = sights.place(registers, box, own_area, rows, gone, numbered, spotted, fold, say)
            for i, others in names.items(): also_called(i, others)
            for kind, name, la, lo, level, locality, also in new: told[len(rows)] = locality; rows.append((kind, name, '|', hood.find(la, lo), la, lo, level, '|'.join(x for x in dict.fromkeys(also) if x and x != fold(name).strip())))

        # OSM'de olmayan kapı numaraları, o adresteki işletmelerden öğrenilir. Aynı numara iki ayrı yerdeyse hangisinin doğru olduğu bilinmez, alınmaz.
        learnt = 0
        for (street_name, number), at in spots.items():
            for la, lo in {(round(a, 1), round(o, 1)): (a, o) for a, o in at}.values():
                mine = [p for p in at if math.hypot(p[0] - la, p[1] - lo) < .05]; la, lo = sorted(mine)[len(mine) // 2]
                if max(math.hypot(p[0] - la, (p[1] - lo) * math.cos(math.radians(la))) for p in mine) * 111195 > 120: continue
                key = (street(named.called[street_name], la, lo), number.split('/')[0].lower())
                if key not in doors: doors[key] = (la, lo); learnt += 1
        say('işletmelerden öğrenilen kapı', learnt)

    # Haritada adı yazmayan benzinlik, eczane, cami…: adlı karşılığı hiçbir kaynakta yoksa ne olduğu yazılır.
    fresh = nameless.fill(blanks, rows, gone, country, fold, flat); rows += [(kind, name, address, hood.find(la, lo), la, lo, level, also) for kind, name, address, la, lo, level, also in fresh]; say('adsız', len(blanks), 'eklenen', len(fresh), dict(Counter(f[1] for f in fresh).most_common()))

    gone |= (again := plug.twice(rows, gone, fold)); say('şarj istasyonu', sum(r[0] == 'charge' for r in rows) - len(again), 'yinelenen', len(again))

    # Her yer, karesinin ortasına göre tam sayıyla yazılır; kapı noktası da yazılan yere göredir.
    mine = [square(r[4], r[5]) for r in rows]
    def shift(sq, la, lo): m = middle(sq); return round((la - m[0]) * FINE), round((lo - m[1]) * FINE)
    def spot(sq, y, x): m = middle(sq); return m[0] + y / FINE, m[1] + x / FINE
    keys = list(doors); gate = roads.gates((rows[k[0]][1], *doors[k]) for k in keys); say('kapı noktaları')
    some = [i for i in range(known, len(rows)) if rows[i][2][0] != '|' and i not in gates]; gates.update(zip(some, roads.gates((rows[i][2].split('|')[0], *rows[i][4:6]) for i in some)))
    # Haritada bütün ülke olabilir: her yerin ili de yazılır. Ayrıntı "sokak|numara|semt|il" olur, adla aynı olan parça boş kalır. Numarası sokağın önüne yazılan ülkede numara "<" ile başlar.
    at = np.array([r[4] for r in rows]), np.array([r[5] for r in rows]); upper, details = regions.find(*at), []
    # İlçe ekranda yazmaz ama aranır: "migros çiftlikköy". Sınırı bilinmiyorsa en yakın ilçe merkezi.
    district = districts.find(*at); within = [d or town.find(r[4], r[5]) for d, r in zip(district, rows)]
    for i, ((kind, name, address, near, la, lo, *_), area) in enumerate(zip(rows, upper)):
        if not turkish and within[i] and within[i] not in (name, near): area, within[i] = within[i], area or within[i]
        area = area or told.get(i) or city.find(la, lo); street_name, number = address.split('|', 1)
        details.append(' '.join(f"{street_name}|{mark if number or kind == 'street' else ''}{number}|{'' if near == name else near}|{'' if area in (name, near) else area}".split()))

    words = lru_cache(1 << 20)(lambda text: frozenset(re.findall(r'[^\W_]+', fold(text)))); squares = defaultdict(list); inside = lambda sq: not only or own_area or (only[0] <= middle(sq)[1] < only[2] and only[1] <= middle(sq)[0] < only[3])
    for i, sq in enumerate(mine):
        if i not in gone and inside(sq): squares[sq].append(i)
    behind, plugged = defaultdict(list), ['|'.join([fold(n), *also]) for n, also in [nameless.terms(country, fold)['charge']]][0]
    for k, g in zip(keys, gate): behind[k[0]].append((k[1], *doors[k], g))
    def line(i, sq):
        kind, name, _, _, la, lo, famous, also = rows[i]; y, x = shift(sq, la, lo); name = ' '.join(name.split())  # kaynaktaki satır sonu ve bölünmez boşluk
        more = within[i] if not (kind == 'town' and famous > 6) and within[i] not in (name, *details[i].split('|')) else ''
        if kind == 'charge': also = '|'.join(dict.fromkeys(filter(None, [*also.split('|'), *plugged.split('|')])))  # "iberdrola recarga", "zes şarj istasyonu"
        # Yunan ve Kiril harflerinin aksanını telefondaki dizin atamaz; sadesi de yazılır.
        if foreign(name): also = '|'.join(dict.fromkeys([fold(name).replace('|', ' '), *filter(None, also.split('|'))]))
        if foreign(details[i] + more): more = f'{more} {fold(details[i] + " " + more)}'
        return kind, name, details[i], y, x, pack_gate(spot(sq, y, x), gates.get(i)), famous, also or None, tight([fold(name), *filter(None, also.split('|'))]) or None, more.strip() or None
    os.makedirs(f'{out}/places', exist_ok=True); os.makedirs(f'{out}/known', exist_ok=True); size = houses = 0
    with tempfile.TemporaryDirectory() as work:
        for sq, who in squares.items():
            # Aynı semtin yerleri yan yana: dosya %4 küçülür. Sırayı telefon verir (bkz. app/src/data/shelf.ts).
            who.sort(key=lambda i: (details[i].split('|')[::-1], rows[i][1])); lines = [line(i, sq) for i in who]; numbers = []
            for n, i in enumerate(who, 1):
                for number, la, lo, g in sorted(behind.get(i, ())): y, x = shift(sq, la, lo); numbers.append((n, number, y, x, pack_gate(spot(sq, y, x), g)))
            # Yüz binlerce adreste geçen sözcükler ("istanbul", "sokak", "5"): arama bunları önek olarak taramaz, yoksa her biri on milisaniyeler sürer. Telefon karelerin sayılarını toplar.
            said, own = Counter(), Counter()
            for r in lines:
                said.update(set().union(*map(words, (r[1] if r[0] == 'street' else '', *r[2].split('|')))))
                if r[0] != 'street': own.update(words(r[1]))
            path = f'{work}/{sq}'; db = sqlite3.connect(path)
            db.executescript('''PRAGMA page_size=1024; PRAGMA journal_mode=OFF; PRAGMA user_version=1;
                CREATE TABLE place(kind TEXT, name TEXT, detail TEXT, y INTEGER, x INTEGER, gate INTEGER, fame INTEGER, also TEXT, tight TEXT, more TEXT);
                CREATE TABLE house(street INTEGER, number TEXT, y INTEGER, x INTEGER, gate INTEGER);
                CREATE TABLE word(term TEXT, told INTEGER, own INTEGER);
                CREATE TABLE about(letters TEXT);''')
            db.executemany('INSERT INTO place VALUES(?,?,?,?,?,?,?,?,?,?)', lines); db.executemany('INSERT INTO house VALUES(?,?,?,?,?)', numbers); db.executemany('INSERT INTO word VALUES(?,?,?)', sorted((w, n, own[w]) for w, n in said.items() if n >= 100))
            db.execute('INSERT INTO about VALUES(?)', (letters(lines),)); db.commit(); db.close(); size += pack(path, f'{out}/places/{sq}-{region}.gz'); os.remove(path); houses += len(numbers)
    # Haritası inmemiş ünlü yerler de aranabilsin. Yerleşimler towns.py'den gelir.
    json.dump([(rows[i][0], rows[i][1], details[i], round(rows[i][4], 5), round(rows[i][5], 5), rows[i][6], rows[i][7] or None) for i in range(len(rows)) if i not in gone and inside(mine[i]) and rows[i][0] != 'town' and rows[i][6] >= FAMOUS], open(f'{out}/known/{region}.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    return {'squares': len(squares), 'bytes': size, 'places': len(rows) - len(ids) - len(gone), 'streets': len(ids), 'houses': houses}


def pack(src, dst):
    with open(src, 'rb') as f, open(dst, 'wb') as g: g.write(data := gzip.compress(f.read(), 9, mtime=0)); return len(data)


MOST = int(os.environ.get('ROWS', 450_000))  # bir seferde işlenen işletme kaydı; bu kadarı (ABD'de 2 milyon kapı numarasıyla) 6 GB bellek tutar


def parts(path, region, extra):
    """Büyük bölgenin parçaları."""
    import duckdb; from regions import Area
    spots = duckdb.connect().execute(f"SELECT lat, lon FROM '{extra}'").fetchnumpy(); boxes = Area(path, region).split(spots['lat'], spots['lon'], MOST)
    return [f"{region}@{','.join(f'{v:g}' for v in b)}" for b in boxes] if len(boxes) > 1 else [region]


def main():
    country, pbf, out = sys.argv[1:4]; beside = re.sub(r'\.osm\.pbf$', '', pbf); only = region = None; extra, more = beside + '.overture.parquet', beside + '.foursquare.parquet'
    if len(sys.argv) > 4:
        if '.json.gz:' in sys.argv[4]:
            from regions import Area; path, region = sys.argv[4].rsplit(':', 1)
            if '@' not in region and os.path.exists(extra) and len(each := parts(path, region, extra)) > 1:
                # Her parça ayrı süreçte kurulur; aynı anda belleğin yettiği kadarı.
                room = os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30; print(region, len(each), 'parça', each, flush=True)
                with ThreadPoolExecutor(max(1, min(int(room / 7.5), (os.cpu_count() or 2) // 2))) as pool: done = list(pool.map(lambda p: subprocess.run([sys.executable, '-I', os.path.abspath(__file__), *sys.argv[1:4], f'{path}:{p}']).returncode, each))
                sys.exit(any(done))
            only = Area(path, region); region = region.replace('@', '.').replace(',', '_')
        else: only = tuple(map(float, sys.argv[4].split(',')))
    print(country, write_places(pbf, out, country, extra, more, only, beside + '.lists', region, beside + '.official'), flush=True)


if __name__ == '__main__': main()
