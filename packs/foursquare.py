"""Overture'da bulunmayan yerleri Foursquare'in açık verisinden alır (FSQ OS Places, Apache-2.0).

    python3 -I foursquare.py <dosya.parquet> <ülke> <batı> <güney> <doğu> <kuzey>      veriyi indirir
    python3 -I foursquare.py <dosya.parquet> <ülke> <areas.json.gz>:<bölge>            bölgenin kutusundakileri indirir

`places.py` bu dosyayı OSM çıkarımının yanında `<kimlik>.foursquare.parquet` adıyla bulursa pakete katar.
Foursquare yeni sürümleri hesap açana veriyor; buradaki Şubat 2025 sürümü Source Cooperative'deki herkese açık kopyadır (source.coop/fused/fsq-os-places).

Kayıtları kullanıcılar açtığı için ev, yol, konser gibi çok çöp var. Aşağıdaki türler ve yıllar, kaydın OSM'de ya da Overture'da karşılığı olma oranına bakılarak
seçildi (Türkiye'nin batısı, 220 bin kayıt): 2024'ten sonra yenilenmiş lokantaların %55'i, bankaların %77'si, eczanelerin %83'ü başka kaynakta da var; yolların %25'i, dağların %9'u.
"""
import os, re, subprocess, sys, time

SOURCE = 's3://us-west-2.opendata.source.coop/fused/fsq-os-places/2025-02-06/places/*.parquet'
FRESH, STALE = '2024', '2022'  # bu yıldan beri yenilenen kayıt: az emin; arada kalan: kapanmış olabilir; daha eskisi alınmaz

# Tür → uygulamadaki tür. En uzun eşleşen başlangıç geçerlidir; None: alınmaz.
KINDS = {k: kind for kind, names in {
    'food': 'Dining and Drinking', 'coffee': 'Dining and Drinking > Cafe, Coffee, and Tea House|Dining and Drinking > Cafeteria|Dining and Drinking > Juice Bar',
    'groceries': 'Retail > Food and Beverage Retail|Retail > Convenience Store|Retail > Market|Retail > Big Box Store|Dining and Drinking > Bakery',
    'shop': 'Retail|Business and Professional Services > Health and Beauty Service|Business and Professional Services > Automotive Service',
    'pharmacy': 'Retail > Pharmacy|Retail > Drugstore', 'hardware': 'Retail > Hardware Store|Retail > Construction Supplies Store', 'garden': 'Retail > Flower Store|Retail > Garden Center', 'library': 'Retail > Bookstore|Community and Government > Library',
    'bank': 'Business and Professional Services > Financial Service > Banking and Finance|Business and Professional Services > ATM', 'laundry': 'Business and Professional Services > Laundry Service|Business and Professional Services > Laundromat|Business and Professional Services > Tailor',
    'office': 'Business and Professional Services|Community and Government > Government Building|Community and Government > Organization',
    'place': 'Business and Professional Services > Wedding Hall|Community and Government > Spiritual Center|Community and Government > Community Center|Community and Government > Housing Development|Community and Government > Residential Building|Community and Government > Cemetery'
             '|Community and Government > Social Club|Landmarks and Outdoors > Plaza|Landmarks and Outdoors > Structure|Landmarks and Outdoors > Campground|Landmarks and Outdoors > Harbor or Marina|Arts and Entertainment > Movie Theater|Arts and Entertainment > Performing Arts Venue',
    'school': 'Community and Government > Education', 'health': 'Health and Medicine', 'hotel': 'Travel and Transportation > Lodging', 'fuel': 'Travel and Transportation > Fuel Station', 'charge': 'Travel and Transportation > Electric Vehicle Charging Station',
    'parking': 'Travel and Transportation > Parking', 'transit': 'Travel and Transportation > Transport Hub|Travel and Transportation > Pier', 'park': 'Landmarks and Outdoors > Park|Landmarks and Outdoors > Beach|Landmarks and Outdoors > Other Great Outdoors',
    'sight': 'Landmarks and Outdoors > Historic and Protected Site|Landmarks and Outdoors > Monument|Landmarks and Outdoors > Castle|Landmarks and Outdoors > Scenic Lookout|Landmarks and Outdoors > Waterfall|Arts and Entertainment > Museum|Arts and Entertainment > Art Gallery'
             '|Arts and Entertainment > Zoo|Arts and Entertainment > Aquarium|Arts and Entertainment > Amusement Park|Arts and Entertainment > Water Park',
    'sport': 'Sports and Recreation|Arts and Entertainment > Stadium',
    None: 'Dining and Drinking > Brewery|Retail > Adult Store|Travel and Transportation > Transport Hub > Bus Stop|Travel and Transportation > Transport Hub > Rental Car Location|Business and Professional Services > Office > Coworking Space|Business and Professional Services > Event Space',
}.items() for k in names.split('|')}
# Çoğu gerçek bir yer değil; telefonu ya da sitesi yazan yeni kayıt ise gerçektir ("Kuş Tekstil", "Budget Rent A Car").
DOUBT = {k: kind for kind, names in {
    'office': 'Business and Professional Services > Office > Coworking Space|Travel and Transportation > Transport Hub > Rental Car Location|Travel and Transportation > Travel Agency|Travel and Transportation > Tourist Information and Service|Business and Professional Services > Event Space',
    'place': 'Arts and Entertainment|Event > Other Event|Community and Government > Cultural Center|Community and Government > Assisted Living|Community and Government > Animal Shelter|Travel and Transportation > Rest Area|Travel and Transportation > Transportation Service|Landmarks and Outdoors > Farm|Landmarks and Outdoors > Garden|Landmarks and Outdoors > Botanical Garden',
    'food': 'Dining and Drinking > Brewery', 'sport': 'Landmarks and Outdoors > Stable'}.items() for k in names.split('|')}
# Eski kaydı da alınan türler: aranınca bulunmaması en çok bunlarda üzer. Ötekilerin eski kaydı kapsamı artırmadan dosyayı büyütüyor (Yalova'dan 207 yerle ölçüldü).
LASTING = {'food', 'coffee', 'groceries', 'hotel', 'health', 'pharmacy', 'fuel', 'charge'}
SHORT = ('Dining and Drinking > Bar', 'Dining and Drinking > Food Court', 'Dining and Drinking > Food Truck', 'Dining and Drinking > Bakery')  # sık kapananlar
# Konut kaydı ancak adından bir site ya da bina olduğu belliyse alınır; gerisi insanların evleridir.
ESTATE = re.compile(r'\b(site(si|leri)?|evleri|konut(lari)?|residence|residans|rezidans|apart(man)?i?|apt|villalari|blok(lari)?|plaza|towers?|kule(si|leri)?|toki|apartments?|condos?|lofts?|homes)\b')
HOME = re.compile(r'\b(evim|evimiz|ev|yuvam|odam|yatagim|annem\w*|babam\w*|teyzem\w*|dedem\w*|kayinvalide\w*|komsu\w*|my home|home sweet home)$')
ODD = re.compile(r"[^\w\s&.'’\-,()/+|@!\"“”:;*%°#]|(\w)\1\1|\.\.\.$")


# Kalıcı yerlerin adı ne olduğunu sonunda söyler: "Gürsu Taksi Durağı", "Setbaşı Köprüsü". Türü yanlış ya da kaydı eski olsa da alınırlar.
LASTS = {w: kind for kind, names in {
    'school': 'okulu ilkokulu ortaokulu lisesi anaokulu koleji universitesi fakultesi yuksekokulu enstitusu kampusu yurdu kresi myo school university college',
    'place': 'cami camii camisi mescidi mescid turbesi koprusu mezarligi taksi taksi_duragi muhtarligi cezaevi karakolu itfaiyesi itfaiye adliyesi kultur_merkezi genclik_merkezi konagi dernegi vakfi cemevi church chapel bridge cemetery police_station fire_station courthouse community_center',
    'office': 'belediyesi hizmet_binasi kaymakamligi valiligi mudurlugu baskanligi odasi kooperatifi sendikasi noterligi noteri vergi_dairesi sanayi_sitesi city_hall town_hall',
    'health': 'hastanesi saglik_ocagi saglik_merkezi asm dispanseri hospital', 'park': 'parki mesire_alani mesire_yeri korusu plaji sahili piknik_alani park beach', 'library': 'kutuphanesi library', 'post': 'ptt ptt_subesi post_office',
    'sight': 'muzesi kalesi aniti seyir_terasi selalesi magarasi kaplicalari museum', 'sport': 'spor_salonu spor_tesisleri spor_kompleksi stadi stadyumu hali_saha hali_sahasi yuzme_havuzu stadium', 'transit': 'iskelesi terminali otogari gari havalimani ferry_terminal train_station',
}.items() for w in names.split()}
# Türü hiç yazmayan kayıtta işi adın herhangi bir sözcüğü söyler: "Bright Beauty Salon", "NetRx Pharmacy". Sıra önemli: "Otel Restaurant" oteldir.
TRADES = [(kind, set(names.split())) for kind, names in (
    ('pharmacy', 'eczane eczanesi pharmacy pharmacie apotheke farmacia apteka apotheek apotek lekarna farmacie gyogyszertar'), ('hotel', 'hotel otel oteli hostel motel pansiyon inn resort suites hostal pension'),
    ('health', 'dental dentist clinic klinik klinigi doktor dr md dmd dds dpm medical veteriner optik hospital therapy chiropractic poliklinigi praxis zahnarzt'), ('school', 'academy akademi akademisi kursu okul school montessori tutoring anaokulu kres kolej'),
    ('sport', 'gym fitness yoga pilates spor judo karate taekwondo boxing crossfit dance'), ('coffee', 'cafe kafe coffee kahve kahvesi caffe kaffee koffie espresso cay'),
    ('food', 'restaurant restoran ristorante restaurante lokantasi lokanta kebap kebab kebabs doner pizza pizzeria burger burgers sushi taqueria tacos grill bistro brasserie trattoria osteria pide pidecisi kofte kofteci corba bar pub diner steakhouse bbq kitchen imbiss cigkofte'),
    ('groceries', 'market marketi supermarket supermarkt grocery bakkal deli bakery firin firini manav kasap supermarche supermercato supermercado backerei boulangerie panificio'),
    ('office', 'llc inc ltd sti as corp pllc law hukuk avukat insurance sigorta emlak gayrimenkul realty insaat muhendislik mimarlik contracting construction consulting danismanlik services hizmetleri gmbh srl sarl bv lojistik nakliyat sanayi electric plumbing roofing'),
    ('shop', 'salon kuafor kuaforu berber barber nail nails beauty spa auto oto otomotiv tire lastik florist flowers cicek jewelers kuyumcu butik boutique giyim tekstil mobilya shop store magazasi laundromat tattoo elektronik iletisim'))]


def said(name, fold):
    """Adın sonundaki kalıcı yer türü ya da None."""
    w = re.findall(r'[^\W_]+', fold(name)); return (LASTS.get('_'.join(w[-2:])) or LASTS.get(w[-1])) if len(w) > 1 else None


def guess(name, fold):
    """Türü yazmayan kaydın adından anlaşılan türü; anlaşılmıyorsa 'place'."""
    if kind := said(name, fold): return kind
    words = set(re.findall(r'[^\W_]+', fold(name))); return next((kind for kind, names in TRADES if words & names), 'place')


def kind_of(labels, table=KINDS):
    """Uygulamadaki tür ya da None."""
    for label in labels or ():
        parts = label.split(' > ')
        for n in range(len(parts), 0, -1):
            if (key := ' > '.join(parts[:n])) in table: return table[key]
    return None


def read(path, bounds, fold):
    """[(tür, ad, adres, enlem, boylam, güven, kent, ülke)], en yeni yenilenen önce. Güven: overture.py'deki sınırlara göre az emin ya da kapanmış olabilir."""
    import duckdb
    w, s, e, n = bounds; out = []
    for name, la, lo, address, town, seen, labels, told, country in duckdb.connect().execute(f"""SELECT name, lat, lon, address, locality, seen, labels, tel OR web OR social, country FROM '{path}'
            WHERE seen >= '{STALE}' AND lon BETWEEN {w} AND {e} AND lat BETWEEN {s} AND {n} ORDER BY seen DESC, id""").fetchall():
        plain = fold(name); lasts = said(name, fold)
        if ODD.search(name) or HOME.search(plain): continue
        kind = kind_of(labels) or (kind_of(labels, DOUBT) if told and seen >= FRESH else None) or lasts or (guess(name, fold) if not labels and told and seen >= FRESH else None)
        if not kind: continue
        if seen < FRESH and (kind not in LASTING or (labels and labels[0].startswith(SHORT))):
            if not lasts: continue
            kind = lasts
        if not lasts and any('Residential Building' in l or 'Housing Development' in l for l in labels or ()) and not ESTATE.search(plain): continue
        if seen < FRESH and not told and not address and name == name.lower(): continue
        out.append((kind, name, address, la, lo, .6 if seen >= FRESH else .3, town, country))
    return out


def download(path, country, boxes, width=2.0):
    """Boylam şeritleri hâlinde, ayrı süreçlerde indirir: bağlantı takılırsa yalnız o şerit yeniden denenir."""
    import duckdb
    from concurrent.futures import ThreadPoolExecutor
    steps = [(w + i * width, s, min(e, w + (i + 1) * width), n) for w, s, e, n in boxes for i in range(int((e - w) / width) + 1)]; parts = [f'{path}.{i}' for i in range(len(steps))]
    def one(i):
        for wait in range(6):
            if os.path.exists(parts[i]): return
            try: subprocess.run([sys.executable, '-I', os.path.abspath(__file__), '--strip', parts[i], country, *map(str, steps[i])], timeout=600)
            except subprocess.TimeoutExpired: pass
            time.sleep(wait * 5)
        raise SystemExit(f'inmedi: {steps[i]}')
    with ThreadPoolExecutor(4) as pool: list(pool.map(one, range(len(steps))))
    print(duckdb.execute(f"COPY (SELECT DISTINCT ON (id) * FROM read_parquet({parts!r})) TO '{path}' (FORMAT parquet, COMPRESSION zstd)").fetchone()[0], 'yer'); [os.remove(p) for p in parts]


def strip(path, country, w, s, e, n):
    import duckdb
    codes = ', '.join(repr(c) for c in country.split(','))
    db = duckdb.connect(); db.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET http_timeout=20000; SET http_retries=6; SET memory_limit='1500MB'; SET threads=6")
    db.execute(f"""COPY (SELECT fsq_place_id AS id, name, latitude AS lat, longitude AS lon, address, locality, country, date_refreshed AS seen, fsq_category_labels AS labels, tel IS NOT NULL AS tel, website IS NOT NULL AS web, instagram IS NOT NULL OR facebook_id IS NOT NULL OR twitter IS NOT NULL AS social
        FROM read_parquet('{SOURCE}') WHERE bbox.xmin >= {w} AND bbox.xmin < {e} AND bbox.ymin BETWEEN {s} AND {n} AND country IN ({codes}) AND date_closed IS NULL AND date_refreshed >= '{STALE}' AND name IS NOT NULL) TO '{path}.part' (FORMAT parquet, COMPRESSION zstd)""")
    os.replace(f'{path}.part', path)


if __name__ == '__main__':
    if sys.argv[1] == '--strip': strip(*sys.argv[2:4], *map(float, sys.argv[4:8]))
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from regions import ALLIES, boxes
        code = sys.argv[2].lower(); download(sys.argv[1], ','.join(sorted({code.upper(), *ALLIES.get(code, '').split()})), boxes(sys.argv[3:]))
