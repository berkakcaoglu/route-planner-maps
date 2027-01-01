"""Zincirlerin ve kurumların kendi yayımladığı şube listeleri: Overture ve Foursquare'den önce, asıl kaynak olarak alınır.

    python3 -I listed.py <klasör> tr      AllThePlaces'in (CC0, alltheplaces.xyz) ülke listelerini indirir

OSM çıkarımının yanındaki `<kimlik>.lists/` klasöründe:
    *.geojson   AllThePlaces taraması; her dosya bir markanın kendi sitesindeki bütün şubeleridir
    *.jsonl     belediyelerin açık verisinden ya da yerin kendi sitesinden elle derlenmiş yerler:
                {"name", "kind", "lat", "lon", "street", "number", "address", "town", "brand", "also": [..], "seen": açık kayıtlardaki adı, "source"}; konumu olmayanın adresi haritada aranır,
                `brand` yazılıysa satır, markanın kendi listesindeki şube sayılır;
                `hall`: içinde bulunduğu alışveriş merkezi; adresinde sokak yerine o yazar
                `near`: [enlem, boylam, metre] yazılıysa sokak yalnız orada aranır (sanayi bölgesi listeleri: aynı sokak adı komşu mahallede de var)
Konumu yazmayan listelerde (BİM, tapu ve vergi daireleri) şube, adresindeki sokağa ve kapı numarasına (bkz. Finder), "Hükümet Konağı" gibi yalnız binası yazanlar o binaya (bkz. Seats) oturtulur; bulunamayan adres tahmin edilmez, atlanır.
"""
import glob, json, math, os, re, subprocess, sys
from collections import Counter, defaultdict
import numpy as np, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plug

SOURCE = 'https://alltheplaces-data.openaddresses.io/runs'
# Tarama bazen boş döner; o zaman bir önceki haftanınki alınır.
RUNS = ('2026-12-26-13-32-33', '2026-12-19-13-33-01', '2026-11-28-13-32-35')  # yeniden eskiye
LISTS = {'tr': 'bim_tr a101_tr sok_tr migros_tr ekomini_tr ptt_tr ziraat_bankasi_tr garanti_bbva_tr halkbank_tr yapi_kredi_tr turkiye_is_bankasi qnb_tr denizbank_tr vakifbank_tr kuveyt_turk_tr teb_tr vakif_katilim_tr arcelik_global_tr erciyes_anadolu_holding_tr '
               'turk_telekom_tr gratis_tr rossmann_tr defacto_tr burger_king_tr popeyes_tr mcdonalds_tr tavuk_dunyasi_tr usta_donerci_tr baydoner_tr hd_iskender_tr carls_jr_tr kadoil_tr bpet_tr teco_tr moil_tr lukoil_tr five_sarj_tr pudo_tr '
               'network_tr beymen_tr desa_tr decathlon_tr ikea_tr bauhaus_tr mazda_tr mitsubishi_tr'}

# Markanın ekranda görünen adı ve insanların yazdığı öteki biçimleri. `whole`: listede bütün şubeleri var; orada olmayan şube kapanmış sayılabilir.
BRANDS = {'BİM': ('BİM', 'bim|bim market|bim birlesik magazalar', True), 'A101': ('A101', 'a101|a 101|a101 market|yeni magazacilik', True), 'Şok': ('Şok', 'sok|sok market|sok marketler|sok magazasi', True),
          'Migros': ('Migros', 'migros|m migros|mm migros|mmm migros|migros ticaret', True), 'Migros Jet': ('Migros Jet', 'migros jet|m jet|migrosjet', True), 'Ziraat Bankası': ('Ziraat Bankası', 'ziraat bankasi|ziraat|tc ziraat bankasi|t c ziraat bankasi|ziraat bank', True),
          'Garanti Bankası': ('Garanti BBVA', 'garanti bbva|garanti bankasi|garanti', True), 'Halkbank': ('Halkbank', 'halkbank|halk bankasi|turkiye halk bankasi|halk bank', True), 'Yapı Kredi': ('Yapı Kredi', 'yapi kredi|yapi kredi bankasi|yapikredi|yapi ve kredi bankasi', True),
          'Türkiye İş Bankası': ('Türkiye İş Bankası', 'turkiye is bankasi|is bankasi|isbank|isbankasi|t is bankasi', True), 'QNB': ('QNB', 'qnb|qnb finansbank|finansbank|qnb bank', True), 'Denizbank': ('DenizBank', 'denizbank|deniz bank', True),
          'Vakıfbank': ('VakıfBank', 'vakifbank|vakif bank|vakiflar bankasi|turkiye vakiflar bankasi', True), 'Kuveyt Türk': ('Kuveyt Türk', 'kuveyt turk|kuveyt turk katilim bankasi|kuveytturk', True), 'TEB': ('TEB', 'teb|turk ekonomi bankasi|teb bankasi', True), 'PTT': ('PTT', 'ptt|ptt subesi|postane|ptt kargo', True),
          'Gratis': ('Gratis', 'gratis', True), 'Burger King': ('Burger King', 'burger king', True), 'Popeyes': ('Popeyes', 'popeyes', True), "McDonald's": ("McDonald's", 'mcdonald s|mcdonalds|mc donalds', True), 'Tavuk Dünyası': ('Tavuk Dünyası', 'tavuk dunyasi', True), 'Lukoil': ('Lukoil', 'lukoil', True), 'Petrol Ofisi': ('Petrol Ofisi', 'petrol ofisi|po petrol ofisi', True), 'TP': ('TP', 'tp|tp petrol|turkiye petrolleri', False),
          'Vestel': ('Vestel', 'vestel|vestel magazasi|vestel bayi|vestel yetkili satici', False), 'Vodafone': ('Vodafone', 'vodafone|vodafone shop|vodafone magazasi|vodafone cep merkezi|vodafone bayi', False), 'Aras Kargo': ('Aras Kargo', 'aras kargo|aras cargo', True),
          'Tarım Kredi Kooperatif Market': ('Tarım Kredi Kooperatif Market', 'tarim kredi kooperatif market|tarim kredi kooperatif marketi|tarim kredi market|tarim kredi marketi|tarim kredi koop market|tarim kredi kooperatifleri market', True),
          'Starbucks': ('Starbucks', 'starbucks|starbucks coffee', True), 'Koton': ('Koton', 'koton', True), 'Penti': ('Penti', 'penti', True), 'Simit Sarayı': ('Simit Sarayı', 'simit sarayi', True), 'Ziraat Katılım': ('Ziraat Katılım', 'ziraat katilim|ziraat katilim bankasi', True), 'Emlak Katılım': ('Emlak Katılım', 'emlak katilim|turkiye emlak katilim|turkiye emlak katilim bankasi|emlak katilim bankasi', True), 'Dünya Katılım': ('Dünya Katılım', 'dunya katilim|dunya katilim bankasi', True),
          'WAT Mobilite': ('WAT Mobilite', 'wat mobilite|wat', False), 'En Yakıt': ('En Yakıt', 'en yakit|enyakit', False),
          "Domino's Pizza": ("Domino's Pizza", 'domino s|dominos|domino s pizza|dominos pizza|domino pizza', False), 'Karaca': ('Karaca', 'karaca|karaca home', False), 'Civil': ('Civil', 'civil|civil magazasi', False), 'LastikPark': ('LastikPark', 'lastikpark|lastik park', False),
          'Weltew Home': ('Weltew Home', 'weltew home|weltew|weltew mobilya', False), 'Mado': ('Mado', 'mado|mado cafe', False), 'Aytemiz': ('Aytemiz', 'aytemiz|aytemiz petrol|aytemiz akaryakit', False), 'Alpet': ('Alpet', 'alpet|alpet petrol', False),
          'Oses Çiğ Köfte': ('Oses Çiğ Köfte', 'oses cig kofte|oses cigkofte|oses', False), 'Çiğköftem': ('Çiğköftem', 'cigkoftem|cig koftem', False), 'Hakmar Express': ('Hakmar Express', 'hakmar express|hakmar ekspres|hakmar', False), 'Özsüt': ('Özsüt', 'ozsut', False),
          'Evidea': ('Evidea', 'evidea', False), 'D&R': ('D&R', 'd r|d ve r', False), 'Happy Center': ('Happy Center', 'happy center|happy center market', False), 'Onur Market': ('Onur Market', 'onur market', False), 'Köfteci Ramiz': ('Köfteci Ramiz', 'kofteci ramiz', False),
          'Pidem': ('Pidem', 'pidem', False), 'Coffy': ('Coffy', 'coffy|coffy cafe', False),
          'Akbank': ('Akbank', 'akbank', True), 'Şekerbank': ('Şekerbank', 'sekerbank|seker bank', True), 'ING': ('ING', 'ing bank|ing', True), 'HSBC': ('HSBC', 'hsbc|hsbc bank', True), 'Fibabanka': ('Fibabanka', 'fibabanka', True), 'Odeabank': ('Odeabank', 'odeabank|odea bank', True),
          'Anadolubank': ('Anadolubank', 'anadolubank', True), 'Alternatif Bank': ('Alternatif Bank', 'alternatif bank|alternatifbank', True), 'Burgan Bank': ('Burgan Bank', 'burgan bank', True),
          # Komagene'nin kendi listesi eksik: Google'da gözle görülen 16 şubenin en az 4'ü (Kovancılar, Kurşunlu, Tunceli, Darende) orada yok.
          'Komagene': ('Komagene', 'komagene|komagene cig kofte|komagene cigkofte|komagene etsiz cig kofte|komagene etsiz cigkofte', False), "Arby's": ("Arby's", 'arby s|arbys', True), 'Sbarro': ('Sbarro', 'sbarro|sbarro pizza|sbarro pizzeria', True), 'Terra Pizza': ('Terra Pizza', 'terra pizza', False),
          'Saat&Saat': ('Saat&Saat', 'saat saat|saat ve saat', False), 'Dagi': ('Dagi', 'dagi', False), 'İşbir Yatak': ('İşbir Yatak', 'isbir yatak|isbir', False), 'Nezih': ('Nezih', 'nezih|nezih kitabevi|nezih kitap kirtasiye|nezih kirtasiye', False), 'Gönül Kahvesi': ('Gönül Kahvesi', 'gonul kahvesi', False),
          'Aker': ('Aker', 'aker|aker esarp', False), 'Showmar': ('Showmar', 'showmar', False), 'Alfemo': ('Alfemo', 'alfemo|alfemo mobilya', False), 'Girne Koleji': ('Girne Koleji', 'girne koleji', False)}
SOLE = {'Komagene', 'Sbarro', "Arby's", 'Terra Pizza'}  # adı başka işletmede geçmeyen yemek zincirleri: arkasından ne gelirse gelsin ("Komagene Dikkaldırım"), türü kahveci ya da dükkân yazılsa da o markadır
KINDS = {'supermarket': 'groceries', 'convenience': 'groceries', 'wholesale': 'groceries', 'bank': 'bank', 'atm': 'bank', 'post_office': 'post', 'post_depot': 'post', 'parcel_locker': 'post', 'fast_food': 'food', 'restaurant': 'food', 'cafe': 'coffee', 'fuel': 'fuel', 'charging_station': 'charge',
         'doityourself': 'hardware', 'furniture': 'shop', 'appliance': 'shop', 'mobile_phone': 'shop', 'clothes': 'shop', 'cosmetics': 'shop', 'chemist': 'shop', 'sports': 'shop', 'car_repair': 'shop', 'car': 'shop'}
DEALER = {'appliance', 'furniture', 'fuel', 'car_repair', 'car'}  # adı şubenin değil bayinin adıdır: "Erdemli Beyaz Eşya"
LEGAL = re.compile(r'\b(limited|ltd|anonim|a ?s|as|sirketi|sirket|sti|san|sanayi|sanayii|ve|tic|ticaret|ticareti|paz|pazarlama|ith|ihr|ithalat|ihracat|insaat|ins|nakliyat|nakliye|nak|turizm|tur|tarim|gida|petrol|akaryakit|urunleri|urun|day|tuk|mall?|mamulleri|taah|koll|ort)\b')


def download(folder, country):
    os.makedirs(folder, exist_ok=True)
    count = lambda p: len(json.load(open(p))['features']) if os.path.exists(p) and os.path.getsize(p) else 0
    for name in LISTS[country].split():
        # Bir zincirin toplayıcısı o hafta bozuk olabilir: en dolu listenin %95'inden az satırı olan yeni liste yerine bir öncekine bakılır.
        path = f'{folder}/{name}.geojson'; found = []
        for i, run in enumerate(RUNS):
            part = f'{path}.{i}'
            subprocess.run(['curl', '-sf', '--max-time', '240', '--retry', '3', '-A', 'map-pack-builder/1.0', '-o', part, f'{SOURCE}/{run}/output/{name}.geojson']); found.append((count(part), part))
        best = next((p for n, p in found if n and n >= .95 * max(found)[0]), None)
        if best: os.replace(best, path)
        for _, part in found:
            if os.path.exists(part): os.remove(part)
        print(name, len(json.load(open(path))['features']) if os.path.exists(path) and os.path.getsize(path) else 'yok')


def read(folder, fold):
    """[{name, kind, brand, atm, la, lo, address, city, also}]; konumu olmayanın la/lo'su None."""
    out = []; clean = lambda s: re.sub(r'\s+', ' ', re.sub(r'[\W_]+', ' ', fold(s or ''))).strip()
    for path in sorted(glob.glob(f'{folder}/*.geojson')):
        for f in json.load(open(path))['features']:
            p, g = f['properties'], f.get('geometry'); what = p.get('amenity') or p.get('shop'); brand = p.get('brand') or p.get('operator')
            kind = plug.kind(KINDS.get(what), fold(p.get('name') or brand or ''))
            if not kind and brand == 'PTT': kind = 'post'
            if not brand or not kind: continue
            name = BRANDS[brand][0] if brand in BRANDS else brand; label = clean(p.get('branch') or (p.get('name') if fold(p.get('name') or '') != fold(brand) else '')); me = clean(name)
            if what in DEALER: label = re.sub(r'\s+', ' ', LEGAL.sub(' ', label)).strip(); also = [label] if len(label) > 4 else []
            elif kind == 'groceries' or what in ('atm', 'parcel_locker') or not label: also = []  # marketin şube adı iç koddur, kimse öyle aramaz
            else: also = [f'{me} {label}' if me not in label else label]
            if what == 'atm': name += ' ATM'
            address = p.get('addr:street_address') or p.get('addr:full') or p.get('addr:street') or ''; number = p.get('addr:housenumber') or ''
            if number and re.search(r'\d', number) and number.lower() not in address.lower(): address += f' No:{re.sub("(?i)^no[:. ]*", "", number)}'
            la, lo = (g['coordinates'][1], g['coordinates'][0]) if g and g.get('type') == 'Point' else (None, None)
            if la is not None and (abs(la) < 1 or abs(lo) < 1): la = lo = None
            out.append(dict(name=name, kind=kind, brand=brand, atm=what == 'atm', la=la, lo=lo, address=address, full=' '.join(filter(None, (address, p.get('addr:full') if p.get('addr:full') != address else '', p.get('branch') if brand == 'BİM' else ''))), city=p.get('addr:state') or p.get('addr:city') or '', also=[a[:60] for a in also if a != me], fame=0))
    for path in sorted(glob.glob(f'{folder}/*.jsonl')):
        for line in open(path):
            if not line.strip(): continue
            p = json.loads(line); address = p.get('address') or ' '.join(filter(None, (p.get('street'), f"No:{p['number']}" if p.get('number') else '')))
            out.append(dict(name=p['name'], kind=plug.kind(p['kind'], fold(p['name'])) or p['kind'], brand=p.get('brand'), atm=False, la=p.get('lat'), lo=p.get('lon'), address=address, full=f"{address} {p.get('town', '')}", city=p.get('town', ''), also=[clean(a) for a in p.get('also', [])], fame=p.get('fame', 0), near=p.get('near'), hall=p.get('hall'), seen=p.get('seen')))
    return out


class Chains:
    """Listesi elimizde olan markaların şubeleri. Öteki kaynaktaki şube 300 metre içindeki listeli şubedir; yanında öyle bir şube yoksa kapanmış ya da yanlış yere atılmıştır."""
    def __init__(self, fold, rows):
        self.fold, self.at, self.placed, self.lost = fold, defaultdict(list), Counter(), Counter(); self.gone, self.blind, self.away, self.where = defaultdict(set), Counter(), Counter(), None; self.heads = defaultdict(list)
        for shown, forms, _ in BRANDS.values():
            for f in forms.split('|'): w = tuple(f.split()); self.heads[w[0]].append((w, shown))
        for v in self.heads.values(): v.sort(key=lambda e: -len(e[0]))
        self.whole = {shown for shown, _, whole in BRANDS.values() if whole}; self.kinds, self.total = defaultdict(set), Counter()
        for r in rows:
            if r['brand']: self.kinds[r['name'].removesuffix(' ATM')].add(r['kind']); self.total[r['name']] += 1

    def add(self, name, kind, la, lo, ref):
        self.placed[name] += 1; self.at[name, int(la * 200), int(lo * 150)].append((la, lo, ref))

    def of(self, name, kind):
        """(marka, ATM mi) ya da None: "Ziraat Bankası Garajlar Şubesi" → Ziraat Bankası."""
        words = tuple(re.findall(r'[^\W_]+', self.fold(name)))
        for form, shown in self.heads.get(words[0], ()) if words else ():
            if words[:len(form)] == form and (kind in self.kinds.get(shown, ()) or shown in SOLE and shown in self.kinds and kind in ('food', 'coffee', 'shop', 'groceries', 'place')):
                rest = words[len(form):]
                # Tek sözcüklük kısa adlar başka işletmelerde de geçer ("Şok Döner", "Garanti Emlak"): kalanı şube bilgisi olmalı.
                if len(form) == 1 and rest and shown not in SOLE and kind != 'bank' and not set(rest) & {'market', 'marketi', 'subesi', 'sube', 'magazasi', 'mah', 'mahallesi', 'cad', 'caddesi', 'sokak', 'avm', 'express', 'indirim', 'birlesik'}: continue
                return shown, 'atm' in rest or 'bankamatik' in rest
        return None

    def twin(self, brand, atm, la, lo, reach=300):
        """En yakın listeli şube: (uzaklık, satır) ya da None. ATM ile şube birbirinin yerine geçer: kaynakların çoğu ayırmaz."""
        k = math.cos(math.radians(la)); a, b = int(la * 200), int(lo * 150)
        near = [(math.hypot(e[0] - la, (e[1] - lo) * k) * 111195 + (n.endswith(' ATM') != atm) * 60, e[2]) for n in (brand, f'{brand} ATM') for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for e in self.at.get((n, i, j), ())]
        best = min(near, default=None); return best if best and best[0] < reach else None

    def only_atm(self, brand, la, lo, reach=300):
        """Yakında bu markanın yalnız bankamatiği mi listeli? Öyleyse öteki kaynaktaki şube onun kendisi değildir (Sarıoğlan'daki Ziraat şubesi 30 metre ötedeki bankamatiğe karışıyordu)."""
        k = math.cos(math.radians(la)); a, b = int(la * 200), int(lo * 150)
        def there(n): return any(math.hypot(e[0] - la, (e[1] - lo) * k) * 111195 < reach for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1) for e in self.at.get((n, i, j), ()))
        return there(f'{brand} ATM') and not there(brand)

    def complete(self, brand, atm, la, lo):
        """Listede olmayan şube kapanmış sayılabilir mi? Listedeki bir şubenin adresi haritada bulunamadıysa bu şube o olabilir: o ilçede hüküm verilmez."""
        name = f'{brand} ATM' if atm else brand; total, lost = self.total[name], self.lost[name]
        if brand not in self.whole or total < (25 if 'bank' in self.kinds.get(brand, ()) else 100) or lost > .25 * (total - self.away[name]): return False
        if lost < .03 * (total - self.away[name]): return True
        if self.where is None or self.blind[name] > .02 * total: return False
        area = int(self.where(np.array([la]), np.array([lo]))[0]); return area >= 0 and area not in self.gone[name]


# ---------------------------------------------------------------- adresi haritada bulmak
NUM = re.compile(r'(\d{1,4})\s*[-/ ]?\s*([a-z])?')
def metres(a, b, c, d): return math.hypot(a - c, (b - d) * math.cos(math.radians(a))) * 111195


def middle_of(values, weights):
    order = np.argsort(values); sums = np.cumsum(weights[order]); return values[order][np.searchsorted(sums, sums[-1] / 2)]


def beside(n, doors, most=10, reach=60):
    """Kapının yeri, sokağın aynı yanındaki bilinen kapılardan: (enlem, boylam, dağılım, en yakın numaraya fark, kaç kapı, arada mı) ya da None.
    İki yan ayrı ayrı numaralanır, 68'in yeri 67'den değil 66 ile 70'ten bilinir. Her kapı çifti bir yer gösterir, ortancası alınır: yanlış iğnelenmiş bir işletme sonucu bozmaz."""
    side = defaultdict(list); k = None
    for d in doors:
        if d[0] % 2 == n % 2 and abs(d[0] - n) <= reach: k = k or math.cos(math.radians(d[2])); side[d[0]].append((d[2] * 111195, d[3] * 111195 * k))
    spots = []
    for m, ps in side.items():
        y, x = float(np.median([p[0] for p in ps])), float(np.median([p[1] for p in ps])); near = sum(math.hypot(p[0] - y, p[1] - x) < 60 for p in ps)
        if near * 2 > len(ps) or len(ps) == 1: spots.append((m, y, x, near))
    spots.sort(key=lambda p: abs(p[0] - n)); spots = spots[:most]; out = []
    if not spots: return None
    for i, a in enumerate(spots):
        for b in spots[i + 1:]:
            step = b[0] - a[0]; far = math.hypot(b[1] - a[1], b[2] - a[2])
            if far > 60 and far / abs(step) > 22: continue  # iki kapının arası, numara farkına göre çok uzun: iğnelerden biri yanlış
            t = (n - a[0]) / step; out.append((a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, (a[3] * b[3]) ** .5 / (1 + 3 * max(0, -t, t - 1)) / (1 + min(abs(n - a[0]), abs(n - b[0])) / 6)))
    first = abs(spots[0][0] - n)
    if not out: return spots[0][1] / 111195, spots[0][2] / 111195 / k, 999, first, 1, False
    y, x, w = map(np.array, zip(*out)); at, on = middle_of(y, w), middle_of(x, w); numbers = [p[0] for p in spots]
    return float(at) / 111195, float(on) / 111195 / k, float(middle_of(np.hypot(y - at, x - on), w)), first, len(spots), min(numbers) < n < max(numbers)


PROVINCES = set('''adana adiyaman afyonkarahisar agri aksaray amasya ankara antalya ardahan artvin aydin balikesir bartin batman bayburt bilecik bingol bitlis bolu burdur bursa canakkale cankiri corum denizli diyarbakir duzce edirne elazig
    erzincan erzurum eskisehir gaziantep giresun gumushane hakkari hatay igdir isparta istanbul izmir kahramanmaras karabuk karaman kars kastamonu kayseri kilis kirikkale kirklareli kirsehir kocaeli konya kutahya malatya manisa mardin mersin mugla mus
    nevsehir nigde ordu osmaniye rize sakarya samsun sanliurfa siirt sinop sirnak sivas tekirdag tokat trabzon tunceli usak van yalova yozgat zonguldak'''.split())
SHORT = {'kmaras': 'kahramanmaras', 'maras': 'kahramanmaras', 'afyon': 'afyonkarahisar', 'urfa': 'sanliurfa', 'surfa': 'sanliurfa', 'antep': 'gaziantep', 'gantep': 'gaziantep', 'icel': 'mersin'}
STREET = {'sokak', 'caddesi', 'bulvari', 'yolu', 'cikmazi', 'meydani', 'kordonu'}; BOUNDS = {'mahallesi', 'koyu', 'mevkii', 'sitesi', 'osb', 'blok', 'apt', 'apartmani'}; NOISE = ('no', 'n', 'nr', 'numara', 'kapi', 'dis')


class Finder:
    """Yazıyla verilmiş adresin haritadaki yeri. Sokak, yazılan ilçenin (ya da mahallenin) içinde aranır; kapı numarası haritadan ve o sokaktaki adresi doğrulanmış işletmelerden bilinir.
    roads: adı olan bütün yollar (Roads); provinces, districts: sınırlar (Regions); words: adresin sözcükleri; doors: [(sokağın bitişik adı, numara, enlem, boylam)]; told: [(adres sözcükleri, enlem, boylam)] mahallelerin yeri bunlardan öğrenilir."""
    def __init__(self, roads, provinces, districts, words, windows, types, fold, doors, told, hoods=()):
        self.roads, self.words, self.windows, self.types, self.fold = roads, words, windows, types, fold
        mid = shapely.line_interpolate_point(roads.lines, .5, normalized=True); x, y = shapely.get_x(mid), shapely.get_y(mid); self.la, self.lo = np.degrees(2 * np.arctan(np.exp(y / 6378137.0)) - np.pi / 2), np.degrees(x / 6378137.0)
        self.shapes = districts.shapes; self.area = self.locate(self.la, self.lo); self.by = {k: np.array(v) for k, v in roads.by.items()}
        bare = lambda n: re.sub(r'[\W_]', '', fold(n)); inside = [shapely.point_on_surface(s) for s in districts.shapes]; home = provinces.find(np.array([p.y for p in inside]), np.array([p.x for p in inside])) if inside else []
        self.province = [bare(n) for n in home]; self.districts = defaultdict(list); self.provinces = defaultdict(list)
        for i, n in enumerate(districts.names):
            own = bare(n); self.provinces[self.province[i]].append(i)
            for form in {own, own.removesuffix('merkez') or own, 'merkez' if own in (self.province[i], f'{self.province[i]}merkez', f'merkez{self.province[i]}') else own}: self.districts[form].append(i)
        # Kapı numaraları: (sokak, ilçe) → [(numara, harf, enlem, boylam)]
        self.doors = defaultdict(list); spots = self.locate(np.array([d[2] for d in doors]), np.array([d[3] for d in doors])) if doors else []
        for (street, number, la, lo), a in zip(doors, spots):
            m = NUM.match(self.fold(str(number)))
            if m and a >= 0: self.doors[street, int(a)].append((int(m[1]), m[2] or '', la, lo))
        # Mahallenin yeri: adresinde adı geçen yerlerin ortancası; hiç yoksa haritadaki adı
        seen = defaultdict(list); where = self.locate(np.array([t[1] for t in told]), np.array([t[2] for t in told])) if told else []
        for (tokens, la, lo), a in zip(told, where):
            if a >= 0 and (h := self.hood(tokens)): seen[h, int(a)].append((la, lo))
        self.hoods = {}
        for key, at in seen.items():
            if len(at) < 3: continue
            la, lo = np.median([p[0] for p in at]), np.median([p[1] for p in at]); far = sorted(metres(la, lo, *p) for p in at); self.hoods[key] = (float(la), float(lo), min(3000, max(600, far[int(len(far) * .8)] * 1.3)))
        # Haritada adı olmayan sokakların yeri de o sokağı yazan işletmelerden öğrenilir: (sokak, ilçe) → [(numara, harf, enlem, boylam, mahalle)]
        self.pins = defaultdict(list)
        for (tokens, la, lo), a in zip(told, where):
            if a < 0: continue
            for name, end, hood in self.phrases(tokens):
                rest = [w for w in tokens[end:end + 4] if w not in NOISE]; m = re.match(r'(?:no?)?(\d{1,4})([a-z]?)$', rest[0]) if rest else None
                self.pins[name, int(a)].append((int(m[1]) if m else 0, m[2] if m else '', la, lo, hood))
        named = self.locate(np.array([h[1] for h in hoods]), np.array([h[2] for h in hoods])) if hoods else []
        for (name, la, lo), a in zip(hoods, named): self.hoods.setdefault((''.join(w for w in words(name) if w not in ('mahallesi', 'koyu')), int(a)), (la, lo, 1500))

    def locate(self, la, lo):
        """Noktaların ilçesi (sıra numarası), yoksa -1."""
        out = np.full(len(la), -1)
        for i, shape in enumerate(self.shapes):
            w, s, e, n = shape.bounds; near = np.flatnonzero((lo >= w) & (lo <= e) & (la >= s) & (la <= n))
            if len(near): shapely.prepare(shape); out[near[shapely.contains_xy(shape, lo[near], la[near])]] = i
        return out

    def away(self, city):
        """"İlçe/İl" yazan yerin ili bu haritada yok mu (başka parçada mı)?"""
        c = re.sub(r'[\W_]', '', self.fold((city or '').split('/')[-1])); return c in PROVINCES and c not in self.provinces

    @staticmethod
    def hood(tokens):
        """Adresteki mahalle: "mesrutiyet mahallesi …" → mesrutiyet."""
        for i, w in enumerate(tokens[:7]):
            if w in ('mahallesi', 'koyu') and i: return ''.join(tokens[:i])
        return ''

    def phrases(self, tokens):
        """Adreste yazan sokaklar [(bitişik adı, bittiği yer, mahalle)]: ad; başta, mahalleden, önceki sokaktan ya da bir yer adından sonra başlar. Haritada olup olmadığına bakılmaz."""
        out, hood = [], self.hood(tokens)
        for j, t in enumerate(tokens[:14]):
            if t not in STREET or not j: continue
            i = j
            while i > 0 and j - i < 6 and tokens[i - 1] not in STREET and tokens[i - 1] not in BOUNDS: i -= 1
            for k in dict.fromkeys([i, *(k for k in range(i + 1, j) if tokens[k - 1] in self.types or ''.join(tokens[i:k]) in self.types)]):
                if k < j and len(''.join(tokens[k:j])) > 1: out.append((''.join(tokens[k:j + 1]), j + 1, hood))
        return out

    def within(self, city, tail):
        """Adresin ilçeleri: yazan ilçe, yoksa ilin bütün ilçeleri. Sokak ve mahalle adları ("İstanbul Caddesi", "Yıldırım Mah.") kent sayılmaz; yazan il bu haritada yoksa sonuç boştur, "Merkez / Kütahya" başka ilin Merkez'inde aranmaz."""
        bare = lambda n: re.sub(r'[\W_]', '', self.fold(n)); c = bare(city); last = tail[-7:]; c = SHORT.get(c, c)
        names = [(n := ''.join(last[i:j])) and SHORT.get(n, n) for i in range(len(last)) for j in range(i + 1, min(len(last), i + 3) + 1) if j == len(last) or (last[j] not in STREET and last[j] not in BOUNDS)]
        every = PROVINCES | self.provinces.keys(); provinces = {n for n in [c, *names] if n and n in every}
        if c and c in every: provinces = {c}
        if len(provinces) > 1: provinces = {next(n for n in reversed(names) if n in provinces)}
        if provinces and not provinces & self.provinces.keys():  # il bu haritada yok; sınırı eksik kalmışsa ilçesi adından bilinir
            lost = [i for n in [c, *reversed(names)] if n for i in self.districts.get(n, ()) if not self.province[i]]; return set(lost[:1])
        found = [i for n in [c, *reversed(names)] if n for i in self.districts.get(n, ()) if not provinces or self.province[i] in provinces]
        own = [i for i in found if i not in self.districts.get(next(iter(provinces), ''), ())] if provinces else found
        if own: return {own[0]} if provinces else set(own)
        return {i for p in provinces for i in self.provinces[p]} if provinces else set(found)

    def around(self, la, lo, r):
        """Verilen daireye sokağı düşen ilçeler."""
        close = np.hypot(self.la - la, (self.lo - lo) * math.cos(math.radians(la))) * 111195 < r; return {int(a) for a in np.unique(self.area[close]) if a >= 0}

    def find(self, address, city='', full='', pins=None, near=None):
        """(derece, enlem, boylam, sokak, numara) ya da None. A: kapı numarası biliniyor, B: iki yanındaki kapıdan, C: kısa sokağın ortası, P: `pins` içindeki iğne (öteki kaynağın aynı markaya koyduğu) adresteki sokağın üstünde.
        Sokak haritada bu adla yoksa: V: türü ya da numarası başka yazılmış ("Lefkoşe Cad." ile "Lefkoşe Sokak"), I: aynı sokağı yazan işletmelerin iğnelerinden kapısı, J: onların ortası."""
        got = self.mapped(address, city, full, pins, near)
        if got or near: return got
        why, tokens = self.why, self.words(address); areas = self.within(city, self.words(full or address)); self.why = why
        if not tokens or not areas: return None
        hood, said = self.hood(tokens), self.phrases(tokens)[::-1]
        for name, end, _ in said:
            kind = tokens[end - 1]; base = name[:-len(kind)]; bare = re.sub(r'(?<=[a-z])\d+$', '', base)  # "Fırat (150) Sokak"
            for other in [bare + kind] * (bare != base and len(bare) > 3) + [b + k for b in dict.fromkeys((base, bare)) if len(b) > 4 and not b.isdigit() for k in ('caddesi', 'sokak', 'bulvari', 'yolu') if k != kind]:
                got = self.namesake(other, areas, hood, tokens[end:], pins) if other in self.by else None
                if got: return 'V' if got[0] in 'AP' else 'v', *got[1:3], other, got[3]
        for name, end, _ in said:
            got = self.told(name, areas, hood, next((w for w in tokens[end:end + 4] if w not in NOISE), ''))
            if got: return got
        return None

    def namesake(self, name, areas, hood, rest, pins):
        """Adı tam tutmayan sokak yalnız adresteki mahalledeyse ve kapısı bulunuyorsa kabul edilir."""
        lines = self.by[name]; lines = lines[np.isin(self.area[lines], list(areas))]; keep = np.zeros(len(lines), bool)
        for a in areas:
            if hood and (hood, a) in self.hoods: la, lo, r = self.hoods[hood, a]; keep |= (self.area[lines] == a) & (np.hypot(self.la[lines] - la, (self.lo[lines] - lo) * math.cos(math.radians(la))) * 111195 < r + 300)
        got = self.on(name, lines[keep], rest, pins) if keep.any() else None; return got if got and got[0] in 'ABDP' else None

    def told(self, name, areas, hood, number):
        """O sokağı yazan işletmelerin iğnelerinden: numara iki iğnede birden ya da komşularıyla uyumluysa kapısı, iğneler bir aradaysa ortaları."""
        near = [p for a in areas for p in self.pins.get((name, a), ())]; mine = [p for p in near if p[4] == hood]
        if hood and mine: near = [p for p in near if p[4] in ('', hood)]
        elif hood and near and all(p[4] for p in near): return None  # aynı adlı sokak başka mahallede
        near = list({(p[0], round(p[2], 4), round(p[3], 4)): p for p in near}.values())
        if len(near) < 2: return None
        la, lo = np.median([p[2] for p in near]), np.median([p[3] for p in near]); core = [p for p in near if metres(la, lo, p[2], p[3]) < 500]
        if len(core) * 3 < len(near) * 2: return None
        m = re.match(r'(?:no?)?(\d{1,4})([a-z]?)$', number); n = int(m[1]) if m else 0; label = (f'{n}/{m[2]}' if m[2] else str(n)).upper() if m else ''
        doors = [p[:4] for p in core if p[0]]; same = [d for d in doors if n and d[0] == n]
        if len(same) > 1:
            la, lo = np.median([d[2] for d in same]), np.median([d[3] for d in same])
            if sum(metres(la, lo, d[2], d[3]) < 60 for d in same) * 3 >= len(same) * 2: return 'I', float(la), float(lo), '', label
        got = beside(n, [d for d in doors if d[0] != n]) if n else None
        if got and same and got[2] <= 100 and metres(*same[0][2:], *got[:2]) < 120: return 'I', *same[0][2:], '', label
        if got and not same and hood and mine and got[4] >= 3 and got[5] and got[2] <= 25 and got[3] <= 6: return 'J', *got[:2], '', label
        close = [p for p in core if not hood or p[4] == hood]
        if len(close) < 2: return None
        la, lo = np.median([p[2] for p in close]), np.median([p[3] for p in close]); far = sorted(metres(la, lo, p[2], p[3]) for p in close); far = far[int(len(far) * .8)] if len(far) > 2 else far[-1]
        return ('J', float(la), float(lo), '', label) if far < (120 if len(close) > 3 else 60) else None

    def mapped(self, address, city='', full='', pins=None, near=None):
        tokens = self.words(address); areas = self.around(*near) if near else self.within(city, self.words(full or address)); self.why = 'ilçe yok'
        if not tokens or not areas: return None
        self.why = 'sokak haritada yok'
        mahalle = self.hood(tokens); start = next((i + 1 for i, w in enumerate(tokens[:7]) if w in ('mahallesi', 'koyu')), 0)
        names = {}
        for name, end in self.windows(tokens[start:] or tokens):
            if len(name) > 4 and name not in self.types and name in self.by and name != mahalle: names.setdefault(name, end)
        for name, end in sorted(names.items(), key=lambda e: (-len(e[0]), e[1])):
            lines = self.by[name]; lines = lines[np.isin(self.area[lines], list(areas))]
            if not len(lines): self.why = 'sokak bu ilçede yok'; continue
            spots = {a: near for a in areas} if near else {a: self.hoods[mahalle, a] for a in areas if (mahalle, a) in self.hoods} if mahalle else {}
            if spots:
                keep = np.zeros(len(lines), bool)
                for a, (la, lo, r) in spots.items(): keep |= (self.area[lines] == a) & (np.hypot(self.la[lines] - la, (self.lo[lines] - lo) * math.cos(math.radians(la))) * 111195 < r + 500)
                if not keep.any(): self.why = 'sokak başka mahallede'; continue
                lines = lines[keep]
            elif len(lines) > 1:
                la, lo = self.la[lines], self.lo[lines]; far = np.hypot(la - np.median(la), (lo - np.median(lo)) * math.cos(math.radians(la[0]))) * 111195
                if far.max() > (2500 if len(areas) == 1 else 700): self.why = 'aynı adlı birkaç sokak'; continue  # hangisi olduğu yazmıyor
            got = self.on(name, lines, (tokens[start:] or tokens)[end:], pins, near is not None)
            if got: return (*got[:3], name, got[3])
            self.why = 'numara bilinmiyor, sokak uzun'
        return None

    def on(self, name, lines, rest, pins, zone=False):
        # Sanayi bölgesinde parseller büyük, kapılar seyrek: iki komşu kapı arası daha uzun olabilir. Bilinen kapılarla sınandı: ortanca hata 33 m, onda dokuzu 300 m'nin altında.
        gap, far = (60, 600) if zone else (40, 260)
        while rest and rest[0] in ('no', 'n', 'nr', 'numara', 'kapi', 'dis'): rest = rest[1:]
        m = re.match(r'(?:no?)?(\d{1,4})([a-z]?)$', rest[0]) if rest else None; mine = shapely.union_all(self.roads.lines[lines]); grow = 1 / math.cos(math.radians(self.la[lines[0]]))
        if m:
            n = int(m[1]); letter = m[2] or (rest[1] if len(rest) > 1 and re.fullmatch('[a-z]', rest[1]) else ''); label = f'{n}/{letter}'.upper() if letter else str(n)
            doors = [d for a in {int(a) for a in self.area[lines]} for d in self.doors.get((name, a), ())]
            if doors:
                pts = shapely.points([self.roads.flat(d[2], d[3]) for d in doors]); near = shapely.distance(pts, mine) < 90 * grow; doors = [d for d, ok in zip(doors, near) if ok]
            same = [d for d in doors if d[0] == n]; same = [d for d in same if d[1] == letter] or same
            if same:
                la, lo = np.median([d[2] for d in same]), np.median([d[3] for d in same]); d = min(same, key=lambda d: metres(la, lo, d[2], d[3])); wide = max(metres(d[2], d[3], e[2], e[3]) for e in same)
                if wide < 150 or sum(metres(d[2], d[3], e[2], e[3]) < 80 for e in same) * 3 >= len(same) * 2: return 'A', d[2], d[3], label
                return None
            side = [d for d in doors if d[0] % 2 == n % 2]; low = max((d for d in side if d[0] < n), default=None, key=lambda d: d[0]); high = min((d for d in side if d[0] > n), default=None, key=lambda d: d[0])
            if low and high and high[0] - low[0] <= gap and metres(*low[2:], *high[2:]) < far:
                t = (n - low[0]) / (high[0] - low[0]); return 'B', low[2] + (high[2] - low[2]) * t, low[3] + (high[3] - low[3]) * t, label
            close = sorted((d for d in doors if abs(d[0] - n) <= 8), key=lambda d: abs(d[0] - n))
            if len(close) > 1 and abs(close[0][0] - n) <= 4 and all(metres(*close[0][2:], *d[2:]) < 120 for d in close[1:3]): return 'B', close[0][2], close[0][3], label
        else: label = ''; doors = same = []
        if pins is not None and len(pins):
            la, lo = self.la[lines], self.lo[lines]; k = math.cos(math.radians(la[0])); near = pins[(pins[:, 0] > la.min() - .02) & (pins[:, 0] < la.max() + .02) & (pins[:, 1] > lo.min() - .02 / k) & (pins[:, 1] < lo.max() + .02 / k)]
            if len(near):
                near = near[shapely.distance(shapely.points([self.roads.flat(*p) for p in near]), mine) < 60 * grow]
                if len(near) and max(metres(*near[0], *p) for p in near) < 90: return 'P', float(near[0][0]), float(near[0][1]), label
        ground = lambda p: (math.degrees(2 * math.atan(math.exp(p.y / 6378137.0)) - math.pi / 2), math.degrees(p.x / 6378137.0)); long = shapely.length(mine) / grow
        if long > 220 and m and doors and not same and not zone and (got := beside(n, doors)):
            # Aynı yandaki kapıların gösterdiği yer. Bilinen kapılarla sınandı: arada kalanda ortanca hata 12 m, onda dokuzu 60 m'nin altında; en yakın kapıdan 3-8 numara ötede 33 m.
            la, lo, spread, first, count, between = got; p = shapely.Point(self.roads.flat(la, lo)); sure = count > 1 and spread <= 50 and (first <= 20 if between else first <= 2)
            if (sure or (count > 1 and spread <= 25 and first <= 8) or (count == 1 and first <= 2)) and shapely.distance(p, mine) < 120 * grow: return 'D', *ground(shapely.get_point(shapely.shortest_line(mine, p), 0)), label
        # Kısa sokağın ortası. Numara o boya sığmıyorsa haritadaki parça sokağın bütünü değildir (Eski Edirne Asfaltı 692).
        if m and not zone and int(m[1]) > max(40, long / 1.5): self.why = 'numara sokağa sığmıyor'; return None
        if long <= (220 if zone else 450) or shapely.minimum_bounding_radius(mine) / grow <= 90: return 'C', *ground(shapely.get_point(shapely.shortest_line(mine, mine.centroid), 0)), label
        return None


# Kapısı değil binası yazılmış adres: "Hükümet Konağı Kat:2 Keles". Binanın yeri, o ilçede bu adı taşıyan yerlerden bilinir.
SEATS = [(re.compile(a), re.compile(b)) for a, b in ((r'\bvalilik\b|\bvaliligi\b', r'valiligi$|hukumetkonagi$'), (r'\bhukumet (konagi|binasi|kon)\b|\bkaymakamlik\b|\bkaymakamligi\b', r'kaymakamligi$|hukumetkonagi$|hukumetbinasi$'),
         (r'\badliye(si)?\b|\badalet sarayi\b', r'adliyesi$|adaletsarayi$|adliyebinasi$'), (r'\bbelediye(si)? (hizmet )?(binasi|sarayi)\b', r'(?<!buyuksehir)belediyesi$|belediyebinasi$|belediyesarayi$|belediyehizmetbinasi$'))]


# Hükümet konağında oturan daireler: konağın kendi iğnesi yoksa ya da tekse yerini bunlar doğrular.
TENANTS = re.compile(r'(tapu|mal|nufus|milliegitim|tapusicil|tarimveorman|yaziisleri)(mudurlugu|amirligi)$|yardimlasmavedayanismavakfi$|sydv$|nufusidaresi$')


class Seats:
    """Bir ilçedeki hükümet konağı, adliye, belediye binası. Haritadaki yer üç, öteki kaynaklardaki iğne bir oy sayılır; oylar 150 metre içinde toplanır, en az iki oy gerekir.
    Hükümet konağına içindeki daireler de oy verir. 49 ilçede haritadaki konakla sınandı: iki ayrı ad bir aradaysa ortanca hata 22-70 m, on ilçenin sekizinde 150 m'nin altında; tek adla on ilçenin altısında yanlış."""
    def __init__(self, finder, known, ready):
        self.finder, tight = finder, lambda name: ''.join(re.findall(r'[^\W_]+', finder.fold(name)))
        spots = {(e[6], e[2], e[3]): 3 for near in known.same.values() for e in near if e[4] is not None and (any(b.search(e[6]) for _, b in SEATS) or TENANTS.search(e[6]))}
        for r in ready:
            if any(b.search(t := tight(r[1])) for _, b in SEATS) or TENANTS.search(t): spots.setdefault((t, r[3], r[4]), 1)
        self.at = defaultdict(list); keys = list(spots); where = finder.locate(np.array([k[1] for k in keys]), np.array([k[2] for k in keys])) if keys else []
        for k, a in zip(keys, where): self.at[int(a)].append((*k, spots[k]))

    def find(self, address, city, full):
        text = ' '.join(re.findall(r'[^\W_]+', self.finder.fold(address))); areas = self.finder.within(city, self.finder.words(full or address))
        if len(areas) != 1: return None
        for wanted, named in SEATS:
            if not wanted.search(text): continue
            here = self.at[next(iter(areas))]; mine = [s for s in here if named.search(s[0])]; score = lambda s: sum(o[3] for o in mine if metres(s[1], s[2], o[1], o[2]) < 150)
            best = max(mine, key=lambda s: (score(s), s[3]), default=None)
            if best and score(best) > 1: return 'K' if best[3] > 1 else 'k', best[1], best[2], '', ''
            if wanted.pattern.startswith(r'\bhukumet'):
                mine = [s for s in here if named.search(s[0]) or TENANTS.search(s[0])]; names = lambda s: len({o[0] for o in mine if metres(s[1], s[2], o[1], o[2]) < 150})
                best = max(mine, key=lambda s: (names(s), bool(named.search(s[0])), s[3]), default=None)
                if best and names(best) > 1: return 'k', best[1], best[2], '', ''
        return None


def place(folder, box, roads, provinces, districts, words, windows, types, fold, judge, houses, ready, checks, hoods, known, say=lambda *_: None):
    """Listelerdeki yerler haritaya konur: (yeni yerler [(tür, ad, sokak, numara, enlem, boylam, ün, kent, öteki adlar)], haritada zaten olanlar [(satır, ad, sokak, numara, öteki adlar)], Chains).
    houses: haritadaki kapılar [(sokak, numara, enlem, boylam)]; ready, checks: overture.gather'ın sonucu; hoods: [(mahalle, enlem, boylam)]; known: haritadaki yerler (overture.Known)."""
    rows = read(folder, fold); chains = Chains(fold, rows); w, s, e, n = box; count = Counter(); plain = lambda name: ''.join(words(name)); finder = seats = None
    def look(r):
        nonlocal finder, seats
        if finder is None:
            doors = [(plain(a), b, la, lo) for a, b, la, lo in houses] + [(c[0], c[2], r[3], r[4]) for r, c in zip(ready, checks) if c and c[2] and c[1] <= 60] + [(c[0], c[2], r['la'], r['lo']) for r, c in zip(inside, ok) if r['la'] is not None and c and c[2] and c[1] <= 60]
            finder = Finder(roads, provinces, districts, words, windows, types, fold, doors, [(words(r[2]), r[3], r[4]) for r in ready if r[2] and r[7] < 3], hoods); seats = Seats(finder, known, ready); chains.where = finder.locate
        return finder.find(r['address'], r['city'], r['full'], pins.get(r['name']), r.get('near')) or (None if r['brand'] else seats.find(r['address'], r['city'], r['full']))
    # Konumu olmayan listenin markası öteki kaynaklarda da iğnelenmiştir; adresindeki sokağın üstünde duran iğne onun yeridir.
    bare = {r['name'] for r in rows if r['la'] is None and r['brand']}; pins = defaultdict(list); chains.look = lambda address, city: look(dict(address=address, city=city, full=f'{address} {city}', name=None, brand=True))
    for r in ready:
        if bare and (mark := chains.of(r[1], r[0])) and mark[0] in bare: pins[mark[0]].append((r[3], r[4]))
    pins = {k: np.array(v) for k, v in pins.items()}
    inside = [r for r in rows if r['la'] is None or (w <= r['lo'] <= e and s <= r['la'] <= n)]; ok = judge.check([(r['address'], r['la'], r['lo']) if r['la'] is not None else (None, (s + n) / 2, (w + e) / 2) for r in inside], False)
    stack = Counter((r['brand'], round(r['la'], 5), round(r['lo'], 5)) for r in inside if r['la'] is not None and not r['atm']); fresh, merged, used, missed = [], [], {}, []
    for r, c in zip(inside, ok):
        name, kind, la, lo = r['name'], r['kind'], r['la'], r['lo']; street = number = ''; level = r['fame']
        doubt = la is None or (c and c[1] > 400) or (r['brand'] and not r['atm'] and stack[r['brand'], round(la, 5), round(lo, 5)] > 2)
        if doubt:
            got = look(r)
            if got: grade, la, lo, street, number = got; count[f'adresinden {grade}'] += 1; level = min(level, 0 if grade in 'APKVI' else -1)
            elif la is None or stack[r['brand'], round(la, 5), round(lo, 5)] > 2: areas = finder.within(r['city'], finder.words(r['full'] or r['address'])); far = not areas and finder.away(r['city']); chains.gone[name] |= areas; chains.away[name] += far; chains.lost[name] += not far; chains.blind[name] += not areas and not far; count[f'bulunamadı: {finder.why}'] += 1; missed.append((finder.why, name, r['address'], r['city'])); continue
            else: level = min(level, -1); count['iğnesi adresinden uzak'] += 1
            if not (w <= lo <= e and s <= la <= n): continue
        elif c and c[1] <= 150: street, number = c[0], c[2] if c[1] <= 60 else ''
        if r.get('hall'): street, number = r['hall'], ''
        find = lambda name: known.find(name, kind, la, lo, '' if r['brand'] else r['city'] or '', True, lambda e: e[4] not in used or metres(la, lo, *used[e[4]]) <= 60)
        twin = find(name) or (find(r['seen']) if r.get('seen') else None); ref = twin[4] if twin else None
        # Haritadaki bir yer, listenin iki şubesinin birden karşılığı olamaz.
        if twin and ref in used and metres(la, lo, *used[ref]) > 60: twin = None
        if twin:
            if ref not in used: merged.append((ref, name, street, number, r['also'])); used[ref] = (la, lo); chains.add(name, kind, *twin[2:4], ref)
            count['zaten var'] += 1; continue
        ref = known.next + len(fresh); fresh.append((kind, name, street, number, la, lo, level, (r['city'] or '').split('/')[-1], r['also']))  # "Gölcük/Kocaeli": aramada il görünür
        known.add(name, kind, la, lo, '' if r['brand'] else r['city'] or '', ref, level); used[ref] = (la, lo);
        if r.get('seen'): known.add(r['seen'], kind, la, lo, r['city'] or '', ref, level)  # sonra gelen açık kayıt aynı yere bağlansın
        chains.add(name, kind, la, lo, ref); count['eklenen'] += 1
    if log := os.environ.get('LISTED_LOG'):  # adresi bulunamayanların dökümü, listeleri düzeltirken bakmak için
        with open(log, 'w', encoding='utf8') as f: f.writelines('\t'.join(m) + '\n' for m in missed)
    say('listeler', len(rows), dict(count)); return fresh, merged, chains


if __name__ == '__main__': download(sys.argv[1], sys.argv[2])
