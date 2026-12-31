"""OpenStreetMap'te olmayan işletmeleri Overture Maps'in açık "places" verisinden alır.

    python3 -I overture.py <dosya.parquet> <batı> <güney> <doğu> <kuzey>      veriyi indirir
    python3 -I overture.py <dosya.parquet> <areas.json.gz>:<bölge>            bölgenin kutusundakileri indirir

`places.py` bu dosyayı OSM çıkarımının yanında `<kimlik>.overture.parquet` adıyla bulursa pakete katar.
Kaynaklar ve lisanslar: Meta, Microsoft ve ötekiler CDLA-Permissive-2.0, Foursquare Apache-2.0, AllThePlaces CC0 (docs.overturemaps.org/attribution).

Gerekenler: pip install duckdb
"""
import math, os, re, sys, unicodedata
from collections import Counter, defaultdict
import numpy as np, shapely
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import foursquare, plug

RELEASE = '2026-12-16.0'
# Güven, yerin hâlâ var olma olasılığıdır; konumun doğruluğuyla ilgisi yok (OSM'deki aynı yerle karşılaştırıldı: 0,3 diliminin iğnesi 0,8 dilimininki kadar doğru).
LEAST, OPEN, SURE = .2, .5, .7
# Pakete yazılan ün: 0 emin, -1 az emin, -2 kapanmış olabilir (uygulamada adın altında yazar).
CLOSED = -2

# Overture'ın kaba türü → uygulamadaki tür. Listede olmayanlar yolculuk hedefi sayılmaz (nehir, dağ, spor takımı, fal).
KINDS = {k: kind for kind, names in {
    'coffee': 'cafe coffee_shop non_alcoholic_beverage_venue smoothie_juice_bar',
    'food': 'restaurant casual_eatery fast_food_restaurant bar food_court food_truck_stand lounge brewery alcoholic_beverage_venue food_and_drink winery distillery',
    'groceries': 'food_and_beverage_store convenience_store superstore warehouse_club_store farmers_market market',
    'fuel': 'gas_station fueling_station', 'charge': 'ev_charging_station',
    'pharmacy': 'pharmacy_and_drug_store',
    'health': 'hospital dental_clinic outpatient_care_facility behavioral_or_mental_health_clinic diagnostics_imaging_or_lab_service health_care physical_medicine_and_rehabilitation medical_service specialized_health_care surgery emergency_department '
              'vision_or_eye_care_clinic complementary_and_alternative_medicine reproductive_perinatal_and_womens_care primary_care_or_general_clinic emergency_or_urgent_care_facility specialized_medical_facility pediatric_clinic urgent_care_clinic specialty_hospital walk_in_clinic general_hospital',
    'post': 'shipping_or_delivery_service', 'bank': 'atm bank_or_credit_union', 'laundry': 'laundry_service', 'library': 'library', 'parking': 'parking parking_garage parking_lot',
    'school': 'elementary_school high_school middle_school preschool college_university campus_building place_of_learning education specialty_school educational_service educational_facility tutoring_service',
    'hotel': 'hotel lodging resort bed_and_breakfast inn private_lodging',
    'sight': 'museum castle monument art_gallery zoo aquarium amusement_park lighthouse fort sculpture_statue amusement_attraction animal_attraction planetarium science_attraction waterfall memorial_site religious_landmark hot_springs public_fountain street_art',
    'park': 'park garden national_park nature_reserve playground dog_park beach forest recreational_trail_or_path',
    'sport': 'gym sport_or_fitness_facility fitness_studio stadium_arena swimming_pool sport_field sport_court skating_rink skate_park golf_course sport_team rodeo sports_and_recreation sport_or_recreation_club sport_league sports_complex',
    'transit': 'airport train_station public_transit_facility_or_service pier rail_facility_or_service ferry_service',
    'shop': 'kiosk fashion_and_apparel_store electronics_store shopping shopping_mall auto_dealer vehicle_dealer vehicle_parts_store department_store sporting_goods_store second_hand_store specialty_store animal_and_pet_store toys_and_games_store office_supply_store '
            'personal_care_and_beauty_store arts_crafts_and_hobby_store discount_store musical_instrument_and_pro_audio_store personal_or_beauty_service wellness_service automotive_service vehicle_service hardware_home_and_garden_store flowers_and_gifts_store books_music_and_video_store',
    'office': 'real_estate_service professional_service event_or_party_service home_service manufacturer travel_service building_or_construction_service corporate_or_business_office government_office financial_service b2b_service technical_service printing_service '
              'media_service attorney_or_law_firm design_service rental_service storage_facility supplier_or_distributor legal_service housing_or_property_service b2b_transportation_and_storage_service agricultural_service b2b_industrial_and_machine_service family_service '
              'b2b_office_and_professional_service b2b_energy_and_utility_service public_utility wholesaler research_institute education_office b2b_science_and_technology_service electric_utility_provider environmental_or_ecological_service radio_station television_station embassy '
              'water_utility_provider political_organization labor_union services_and_business ticket_office_or_booth school_district_office natural_gas_utility_provider security_service government_department telecommunications_service industrial_facility_or_service recreational_equipment_rental food_service travel_and_transportation air_transport_facility_or_service animal_or_pet_service',
    'place': 'muslim_place_of_worship christian_place_of_worship jewish_place_of_worship buddhist_place_of_worship hindu_place_of_worship place_of_worship religious_organization arts_and_entertainment social_or_community_service community_and_government public_plaza '
             'arcade music_venue condominium community_center senior_living_facility military_site military_base campground rv_park civic_organization police_station event_venue cultural_center movie_theater courthouse theatre_venue historic_site farm dance_club '
             'nightlife_venue comedy_club marina fire_station jail_or_prison fairgrounds performing_arts_venue gaming_venue social_club casino arts_and_crafts_space youth_organization public_safety_service taxi_or_ride_share_service cemetery apartment food_bank rest_stop country_club festival_venue public_restroom bridge makerspace civic_center',
}.items() for k in names.split()}
# İnce tür kabasından farklı bir yere gidiyorsa.
FINE = {'hardware_store': 'hardware', 'building_supply_store': 'hardware', 'home_improvement_store': 'hardware', 'lighting_store': 'hardware', 'lumber_store': 'hardware', 'nursery_and_gardening_store': 'garden', 'florist': 'garden', 'bookstore': 'library', 'used_bookstore': 'library',
        'academic_bookstore': 'library', 'comic_books_store': 'library', 'veterinarian': 'health', 'emergency_pet_hospital': 'health', 'pet_groomer': 'shop', 'town_hall': 'place', 'tobacco_shop': 'shop', 'dry_cleaning': 'laundry', 'laundromat': 'laundry', 'currency_exchange': 'bank', 'cave': 'sight', 'truck_stop': 'fuel'}


def download(path, boxes):
    import duckdb
    db = duckdb.connect(); there = ' OR '.join(f'(bbox.xmin BETWEEN {w} AND {e} AND bbox.ymin BETWEEN {s} AND {n})' for w, s, e, n in boxes)
    db.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2'; SET memory_limit='5GB'; SET http_retries=6; SET http_timeout=60000")
    db.execute(f"""COPY (SELECT id, names.primary AS name, basic_category AS basic, taxonomy.primary AS cat, confidence, operating_status AS status, (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat,
          addresses[1].freeform AS address, addresses[1].locality AS locality, addresses[1].country AS country, brand.names.primary AS brand, list_distinct(list_transform(sources, lambda x: x.dataset)) AS sources
        FROM read_parquet('s3://overturemaps-us-west-2/release/{RELEASE}/theme=places/type=place/*')
        WHERE {there}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)""")
    print(db.execute(f"SELECT count(*) FROM '{path}'").fetchone()[0], 'yer')


# ---------------------------------------------------------------- adlar
PHONE, POSTCODE, URL = re.compile(r'\d[\d ()-]{8,}\d'), re.compile(r',.*\b\d{5}\b|\b\d{5}\b.*,'), re.compile(r'https?://|www\.', re.I)
TAIL = re.compile(r'\s+(?:[|•·]|::|//)\s*.*$')
LOWER_TR = str.maketrans({'I': 'ı', 'İ': 'i'})
FIRM = re.compile(r'\b(?:Llc|Pllc|Lp|Llp|Dds|Dmd|Gmbh)\b')  # şirket sicili her sözcüğün yalnız baş harfini büyük yazıyor
SMALL = {'ve', 'ile', 'and', 'of', 'the', 'de', 'la', 'le', 'by', 'at', 'in', 'for'}
ENGLISH = {'ice', 'in', 'inn', 'ink', 'island', 'it', 'is', 'international', 'interior', 'india', 'indian', 'italian', 'irish', 'iron', 'idea', 'icon', 'image', 'inside', 'i', 'iphone'}


def tidy(name, turkish, brands={}):
    """Adı ekranda gösterilecek hale getirir; ad değilse (telefon, adres, süs) None. `brands`: harfi az markalar ("A101", "76"), sadeleştirilmiş yazılışından."""
    s = unicodedata.normalize('NFKC', name or '').replace('_', ' ')
    s = ''.join(c if unicodedata.category(c)[0] in 'LNPZ' or c in '+&°$€£|' or unicodedata.category(c) == 'Mn' else ' ' for c in s)
    s = re.sub(r'\s+', ' ', s).strip(' -–—|·•:;,._*/\\"\'“”')
    if len(s) > 34: s = TAIL.sub('', s).strip(' -–—|')
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 3 and (brand := brands.get(re.sub(r'[\W_]', '', s).lower())): return brand
    if len(letters) < 2 or len(s) > 64 or PHONE.search(s) or POSTCODE.search(s) or URL.search(s): return None
    # Haritanın dili Latin, Yunan ve Kiril harfli; yalnız başka alfabeyle yazılmış ad aranamaz.
    if sum(unicodedata.name(c, '').split(' ')[0] in ('LATIN', 'GREEK', 'CYRILLIC') for c in letters) * 2 < len(letters): return None
    words = s.split(' ')
    if s.upper() == s and (len(words) > 2 or len(letters) > 12):  # "YILMAZLAR GIDA PAZARLAMA": bağırmasın
        low = (lambda w: w.translate(LOWER_TR).lower()) if turkish else str.lower
        s = ' '.join(w if len(w) < 3 or any(ch.isdigit() for ch in w) or '.' in w[:-1] else w[0] + low(w[1:]) for w in words)
    elif s.lower() == s and '.' not in s:  # "hidden back": özensiz yazılmış, adın baş harfleri büyük gösterilir
        s = ' '.join(w if i and w in SMALL else ('İ' if turkish and w[0] == 'i' and w not in ENGLISH else w[0].upper()) + w[1:] for i, w in enumerate(words))
    return FIRM.sub(lambda m: {'llc': 'LLC', 'pllc': 'PLLC', 'lp': 'LP', 'llp': 'LLP', 'dds': 'DDS', 'dmd': 'DMD', 'gmbh': 'GmbH'}[m[0].lower()], s)


# ---------------------------------------------------------------- adresler
def windows(tokens, longest=6):
    """Adreste sokak adı olabilecek bütün ardışık sözcük öbekleri: [(bitişik yazılışı, bittiği yer)]. "125/2. Sokak", "2. Sokak" değildir."""
    n = len(tokens); return [(''.join(tokens[i:j]), j) for i in range(n) if not (i and tokens[i][0].isdigit() and tokens[i - 1].isdigit()) for j in range(i + 1, min(n, i + longest) + 1)]


NUMBER = re.compile(r'\d+[a-z]?')
def number_after(tokens, at, first):
    """Sokak adından sonraki (ABD'de önceki) kapı numarası."""
    if first:
        return tokens[at - 1].upper() if at > 0 and NUMBER.fullmatch(tokens[at - 1]) else ''
    rest = tokens[at:at + 4]
    while rest and rest[0] in ('no', 'n', 'nr', 'numara', 'kapi'): rest = rest[1:]
    if not rest: return ''
    m = NUMBER.fullmatch(re.sub(r'^no?(?=\d)', '', rest[0]))
    if not m: return ''
    extra = rest[1] if len(rest) > 1 and re.fullmatch('[a-z]', rest[1]) else ''  # "88/A"
    return (m.group() + ('/' + extra if extra else '')).upper()


HEADING = {'n': 'north', 's': 'south', 'e': 'east', 'w': 'west', 'ne': 'northeast', 'nw': 'northwest', 'se': 'southeast', 'sw': 'southwest'}  # "170 S Van Ness Ave"


class Doors:
    """Adresi yol ağıyla karşılaştırır: iğne gerçekten yazdığı sokakta mı?"""
    def __init__(self, roads, words, types): self.roads, self.words, self.types = roads, words, types

    def check(self, rows, first):
        """rows: [(adres, enlem, boylam)] → her biri için (sokağın bitişik adı, sokağa uzaklık, numara) ya da None. Uzaklık metre; aynı adlı sokak 15 km içinde yoksa bilinmiyor demektir."""
        flat, by = self.roads.flat, self.roads.by
        asks, tokens = defaultdict(list), []
        for i, (address, la, lo) in enumerate(rows):
            t = self.words(address) if address else []
            if first: t = [HEADING.get(w, w) if 0 < k < len(t) - 1 or (k and w in ('n', 's', 'e', 'w')) else w for k, w in enumerate(t)]
            tokens.append(t)
            for name in {w for w, _ in windows(t)}:
                if len(name) > 4 and name not in self.types and name in by: asks[name].append(i)
        best = [None] * len(rows); pts = shapely.points([flat(la, lo) for _, la, lo in rows]); grow = np.array([1 / math.cos(math.radians(la)) for _, la, _ in rows])
        for name, who in asks.items():
            who = np.array(who); (a, _), d = shapely.STRtree(self.roads.lines[by[name]]).query_nearest(pts[who], max_distance=15000 * grow[who].max(), return_distance=True, all_matches=False)
            for k, dist in zip(a.tolist(), d.tolist()):
                i = int(who[k]); m = dist / grow[i]; was = best[i]
                # Yakındaki sokaklardan adı en uzun olanı: "Gazi" ile "Gazi Paşa Caddesi" ikisi de geçiyorsa ikincisi.
                rank = (m > 150, -len(name) if m <= 150 else m)
                if was is None or rank < was[0]: best[i] = (rank, name, m)
        out = []
        for t, b in zip(tokens, best):
            if b is None: out.append(None); continue
            _, name, m = b; j = next(j for w, j in windows(t) if w == name); size = next(k for k in range(1, 7) if j - k >= 0 and ''.join(t[j - k:j]) == name)
            out.append((name, m, number_after(t, j - size if first else j, first)))
        return out


# ---------------------------------------------------------------- yinelenenler
FILLER = {'cafe', 'kafe', 'coffee', 'kahve', 'restaurant', 'restoran', 'lokantasi', 'market', 'marketi', 'magazasi', 'sube', 'subesi', 'bar', 'pub', 'hotel', 'otel', 'oteli', 've', 'and', 'the', 'co', 'inc', 'llc', 'ltd', 'sti', 'as', 'tic', 'san', 'shop', 'store', 'atm', 'eczanesi', 'eczane',
          'pharmacy', 'kuafor', 'salonu', 'cadde', 'avm', 'turkiye', 'bistro', 'house', 'roastery', 'official', 'ozel'}


INSTITUTION = {'health', 'school', 'transit', 'sight', 'park', 'library'}
# Kurumun türünü söyleyen sözcükler: adı bunlardan başka iki sözcükte tutan iki okul iğnesi, 45 metreden uzak da olsa aynı okuldur.
SORTS = set('okulu ilkokulu ilkogretim ortaokulu lisesi anaokulu anadolu mesleki teknik imam hatip fen kiz erkek koleji kolej universitesi fakultesi hastanesi devlet merkezi saglik aile mezarligi parki muzesi kutuphanesi halk school elementary primary middle high college university hospital clinic park museum library public community center centre grundschule gymnasium schule ecole lycee college colegio escuela scuola istituto szkola podstawowa '
            'vergi dairesi mudurlugu baskanligi belediyesi belediye ilce il milli egitim tapu nufus adliyesi kaymakamligi valiligi emniyet polis amirligi jandarma karakolu muhtarligi mahallesi mahalle noterligi noteri hizmet binasi '
            'toplum agiz dis camii cami mescidi ziraat odasi ofisi'.split())
MOSQUE = {'camii', 'cami', 'mescidi', 'mescit'}
# Adın ya da türün söylediği iş: "Fatih Otel" ile "Fatih Eczanesi"nin ayırt edici sözcüğü aynıdır ama ikisi ayrı yerdir.
TRADE = {w: t for t, names in dict(eat='cafe kafe coffee kahve restaurant restoran lokantasi bar pub bistro roastery kebap pide firin pastanesi', shop='market marketi magazasi shop store', stay='hotel otel oteli motel pansiyon', drugs='eczanesi eczane pharmacy', cash='atm',
                                   hair='kuafor kuaforu berber', faith='cami camii mescidi church', learn='okulu ilkokulu ortaokulu lisesi anaokulu school').items() for w in names.split()}
WORK = dict(food='eat', coffee='eat', groceries='shop', shop='shop', hardware='shop', hotel='stay', pharmacy='drugs', bank='bank', school='learn')
# Adında bir iş söyleyen yerin türü bunlardan biridir. Aynı sözcüğü taşıyan başka türde kayıt başka yerdir: "Opet Cafe" istasyonun, "Referans Eczanesi" yanındaki büronun kendisi değildir.
FITS = dict(eat={'food', 'coffee', 'groceries', 'shop', 'place', 'hotel'}, drugs={'pharmacy', 'health', 'shop', 'place'}, stay={'hotel', 'food', 'coffee', 'place'}, hair={'place', 'shop', 'health'}, faith={'place', 'sight'}, learn={'school', 'place', 'office', 'sport'}, shop={'groceries', 'shop', 'food', 'hardware', 'garden', 'place', 'fuel'})
# Yerleşimin kendisini anlatan ekler. Adında bunlardan başka sözcük de olan kayıt, mahallesinin ya da köyünün adını taşıyan başka bir yerdir: "Kordonboyu Eczanesi".
SETTLED = set('mahallesi mahalle mah mh koyu koy merkez merkezi kasabasi beldesi ilcesi ilce semti semt sehir sehri village town city centre center downtown neighborhood neighbourhood dorf ville commune'.split())


class Known:
    """Haritada zaten olan yerler. Aynı ad, bir iki sözcük fark etse de yakındaysa aynı yerdir. `ref`: yerin satırı; aynı yer yeniden gelirse öteki adı ve adresi ona eklenir."""
    def __init__(self, fold): self.fold, self.same, self.word, self.first, self.famous, self.holy, self.cities = fold, defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), set(); self.hush = defaultdict(list)

    def shape(self, name, town=''):
        """(bitişik yazılışı, ayırt edici sözcükler): "Hidden Back Coffee Yalova" → {hidden, back}."""
        words = re.findall(r'[^\W_]+', self.fold(name)); place = set(re.findall(r'[^\W_]+', self.fold(town))); core = frozenset(w for w in words if w not in FILLER and w not in place)
        if place and core <= SORTS: core = frozenset(w for w in words if w not in FILLER)  # "Nilüfer Vergi Dairesi": ilçe adı atılırsa geriye ayırt eden bir şey kalmaz
        return ''.join(words), core or frozenset(words)

    @staticmethod
    def away(kind): return 1000000 * (kind == 'charge')  # marketin otoparkındaki "Lidl" şarj istasyonu marketin kendisi değildir: ayrı ızgarada durur

    def add(self, name, kind, la, lo, town='', ref=None, fame=0):
        tight, core = self.shape(name, town); at, me = (int(la * 400) + self.away(kind), int(lo * 300)), (core, kind, la, lo, ref, self.trade(name, kind), tight, self.said(name, kind))
        # Durak, tepe, göl, trafo: adını çoğu zaman yanındaki yerden alır ("Devlet Hastanesi" durağı). O yerin kendisi sayılmaz; yalnız türdeşi ve tam adı tutan kayıt odur.
        if ref is not None and ref >= 0 and fame == -1: self.hush[tight].append(me); return
        if kind == 'town' and fame > 5: self.cities.add(tight)
        for key in {tight, ''.join(sorted(core))}: self.same[at, key].append(me)
        for w in core: self.word[at, w].append(me)
        if core: self.first[at, min(core)].append(me)
        if MOSQUE & set(re.findall(r'[^\W_]+', self.fold(name))): self.holy[at].append(me)
        if ref is not None and ref >= 0 and kind != 'charge':  # haritadaki yer: herkesin bildiği yer ülkede, kurum ise kentinde o adla tektir
            if fame > 1 and len(tight) > 6: self.famous[tight].append((me, 120000))
            elif kind in INSTITUTION and len(tight) > 11: self.famous[tight].append((me, 15000))

    def trade(self, name, kind): return {TRADE[w] for w in re.findall(r'[^\W_]+', self.fold(name)) if w in TRADE} or ({WORK[kind]} if kind in WORK else set())

    def said(self, name, kind): return {TRADE[w] for w in re.findall(r'[^\W_]+', self.fold(name)) if w in TRADE} | ({'drugs'} if kind == 'pharmacy' else set())

    def find(self, name, kind, la, lo, town='', loose=False, free=None):
        """Aynı yerin satırı ya da None. `loose`: türü ve iğnesi kabaca verilmiş kaynak; aynı ad 250 metre içinde aynı yer sayılır. `free`: verilirse aynı adlılardan önce onun kabul ettiklerinin en yakını (başka şubenin karşılığı olmuş yer atlanır)."""
        tight, core = self.shape(name, town); a, b, k = int(la * 400) + self.away(kind), int(lo * 300), math.cos(math.radians(la)); keys, trade = {tight, ''.join(sorted(core))}, self.trade(name, kind)
        around = [(i, j) for i in (a - 1, a, a + 1) for j in (b - 1, b, b + 1)]
        near = lambda e, reach: math.hypot(e[2] - la, (e[3] - lo) * k) * 111195 < reach
        said, more = self.said(name, kind), {w for w in re.findall(r'[^\W_]+', self.fold(name)) if w not in SETTLED and w not in self.cities} - set(re.findall(r'[^\W_]+', self.fold(town)))
        def apart(e):
            """Adı tutan ama işi başka olan yer."""
            if trade and e[5] and not trade & e[5]: return True
            if kind == e[1]: return False
            if e[1] == 'town': return any(w not in e[6] for w in more)
            return any(mine and not any(other in FITS.get(t, (other,)) for t in mine) for mine, other in ((said - e[5], e[1]), (e[7] - trade, kind)))
        def part(small, e):
            """Birinin adı ötekinin içindeyse: "Hidden Back" ile "Hidden Back Roastery". Çevrede çok geçen sözcük ("Gemlik") bir yeri anlatmaya yetmez."""
            if apart(e) or not near(e, 120 if loose or kind in INSTITUTION and e[1] == kind and len(small - SORTS) > 1 else 45): return False
            close = near(e, 45) and e[1] == kind
            if not close and (not (loose or kind in INSTITUTION) or (len(small) < 2 and (len(min(small)) < 7 or not trade & e[5]))): return False
            return sum(small <= o[0] for at in around for o in min((self.word.get((at, w), ()) for w in small), key=len)) <= (6 if close else 3)
        if free and (mine := [e for at in around for key in keys for e in self.same.get((at, key), ()) if (e[6] == tight or not apart(e)) and near(e, 250 if loose else 90 if e[1] == kind else 60) and free(e)]):
            return min(mine, key=lambda e: math.hypot(e[2] - la, (e[3] - lo) * k))
        for at in around:
            # Zincirin iki şubesi yan yana sokaklarda olabilir; aynı adın 90 metre içindeki ikinci iğnesi ise aynı yerdir.
            for key in keys:
                for e in self.same.get((at, key), ()):
                    if (e[6] == tight or not apart(e)) and near(e, 250 if loose else 90 if e[1] == kind else 60): return e
            if core:
                for e in min((self.word.get((at, w), ()) for w in core), key=len):
                    if core <= e[0] and part(core, e): return e
            for w in core:
                for e in self.first.get((at, w), ()):
                    if e[0] <= core and part(e[0], e): return e
        # Bir binada iki cami olmaz: listedeki adı haritadakinden farklıysa ("Merkez Camii", "Akharem Camii") öteki adıdır.
        if loose and MOSQUE & set(re.findall(r'[^\W_]+', self.fold(name))):
            around_me = [(math.hypot(e[2] - la, (e[3] - lo) * k) * 111195, n, e) for n, at in enumerate(around) for e in self.holy.get(at, ())]
            if around_me and min(around_me, key=lambda x: x[:2])[0] < 60: return min(around_me, key=lambda x: x[:2])[2]
        for e in self.hush.get(tight, ()):
            if (e[1] == kind or kind in ('place', 'sight', 'park') and e[1] == 'park') and near(e, 150 if kind == 'transit' else 3000 if e[1] == 'park' else 250): return e
        # Aynı adlı uzak iğnesi başka bir yer değildir: 20 km ötedeki "Galata Kulesi", kentin öbür ucundaki "Sinop Devlet Hastanesi".
        for e, reach in self.famous.get(tight, ()) if kind != 'charge' else ():
            if near(e, reach) and (e[1] == kind or kind in ('place', 'sight', 'transit', 'park', 'office') or len(tight) > 11): return e
        return None


# ---------------------------------------------------------------- yanlış yere atılmış ünlü adlar
# İnsanlar bulundukları yerde "Antalya Havalimanı", "Ayder Yaylası" diye kayıt açıyor; kopya, arayanı yüzlerce kilometre yanlışa götürür.
PUBLIC = {'place', 'park', 'sight', 'transit', 'office', 'school', 'sport', 'health', 'library', 'parking'}
SEATS = re.compile(r'(havalimani|havaalani|gari|otogari|terminali|universitesi|hastanesi|valiligi|muzesi|kalesi|stadi|stadyumu|adliyesi|belediyesi|meydani|carsisi|garajlari)$')
SINGLE = re.compile(r'(yaylasi|golu|selalesi|kanyonu|antikkenti?|orenyeri|manastiri|kalesi|magarasi|milliparki|havalimani|havaalani|universitesi|muzesi|kayakmerkezi|adasi|baraji|dagi|vadisi|kulesi|sarayi|kaplicalari|tabiatparki)$')


def strays(ready, rows, fold, regions):
    """({ready'deki sıra: neden}, {rows'taki sıra}): yanlış yerdeki kopyalar. `rows`: haritadaki yerler [(tür, ad, enlem, boylam, ün, öteki adlar)], `regions`: il sınırları.
    Türkiye'nin 2,8 milyon yeriyle denendi: silinenlerden örnek alınan 60 kaydın 56'sı gerçekten yanlış yerdeydi."""
    bare = lambda n: re.sub(r'[\W_]', '', fold(re.sub(r'\([^)]*\)', '', n))) or re.sub(r'[\W_]', '', fold(n)); away = lambda a, b: metres(a, b) / 1000
    out, models, famous, spots, count, copies = {}, set(), defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(list); names = [bare(r[1]) for r in ready]; mine = [bare(r[1]) for r in rows]
    for n in [*names, *mine]: count[n] += 1
    called = [{m, *(bare(a) for a in also.split('|') if len(a) > 7)} for m, (*_, also) in zip(mine, rows)]
    # Köy ve mahalle adı başka yerde de olur; anıt, müze, havalimanı, üniversite ise tektir.
    for own, m, (kind, _, la, lo, fame, _) in zip(called, mine, rows):
        if fame > 1 and (kind not in ('place', 'town') or fame > 4 or SINGLE.search(m)):
            for n in own:
                if len(n) > 6: famous[n].append(((la, lo), fame))
    for own, (_, _, la, lo, *_) in zip(called, rows):
        for n in own & famous.keys(): spots[n].append((la, lo))
    for n, at in spots.items():  # haritada birkaç kentte birden olan ad ("Saat Kulesi", "Merkez Camii") tek bir yeri anlatmaz
        towns, most = [], 2 if max(f for _, f in famous[n]) > 3 else 1
        for p in at:
            if all(away(p, t) > 12 for t in towns): towns.append(p)
            if len(towns) > most: del famous[n]; break
    # Minyatür parkındaki maketler: "Sümela Manastırı", İstanbul.
    for i, (m, (kind, _, la, lo, fame, _)) in enumerate(zip(mine, rows)):
        if fame < 1 and kind in ('place', 'sight') and m in famous and len(m) > 8 and any(f > 4 for _, f in famous[m]) and min(away((la, lo), p) for p, _ in famous[m]) > 5: models.add(i)
    home = regions.find(np.array([r[3] for r in ready]), np.array([r[4] for r in ready])) if ready else []; provinces = {bare(n) for n in regions.names}
    for i, (r, n) in enumerate(zip(ready, names)):
        kind, name, la, lo, words = r[0], r[1], r[3], r[4], r[1].split()
        if n in famous and ((kind in PUBLIC and (len(words) > 1 or kind in ('place', 'sight', 'park', 'transit'))) or (len(words) > 1 and len(n) > 8 and count[n] < 5 and any(f > 2 for _, f in famous[n]))) and min(away((la, lo), p) for p in spots[n]) > 1: out[i] = 'ünlü'; continue
        # "Antalya Havalimanı" Yalova'da olamaz.
        if kind in PUBLIC and 1 < len(words) < 5 and home[i] and (first := bare(words[0])) in provinces and first != bare(home[i]) and SEATS.search(n): out[i] = 'il'; continue
        if kind in PUBLIC and len(n) > 7 and SINGLE.search(n): copies[n].append((la, lo, home[i], i))
    for m, (kind, _, la, lo, *_) in zip(mine, rows):
        if m in copies: copies[m].append((la, lo, None, -1))
    # Kopyaların çoğu bir yerdeyken başka ilde tek başına duran, yanlış yerdedir.
    for n, at in copies.items():
        if not 3 < len(at) < 61: continue
        groups = []
        for p in at:
            near = next((g for g in groups if away(g[0], p) < 25), None)
            if near: near.append(p)
            else: groups.append([p])
        groups.sort(key=len, reverse=True)
        if len(groups) < 2 or len(groups[0]) < 3 or len(groups[0]) < 3 * len(groups[1]): continue
        there = {p[2] for p in groups[0]}
        for g in groups[1:]:
            for p in g:
                if p[3] >= 0 and p[2] not in there: out[p[3]] = 'küme'
    return out, models


# ---------------------------------------------------------------- hepsi bir arada
def read(path, bounds):
    import duckdb
    w, s, e, n = bounds
    return duckdb.connect().execute(f"""SELECT name, basic, cat, confidence, lat, lon, address, locality, country, brand, sources FROM '{path}'
        WHERE confidence >= {LEAST} AND name IS NOT NULL AND lon BETWEEN {w} AND {e} AND lat BETWEEN {s} AND {n} AND coalesce(status, '') <> 'permanently_closed' ORDER BY confidence DESC, id""").fetchall()


class Count(defaultdict):
    """Neyin neden alındığını sayar; `trace` verilirse örnekleri de ona yollar."""
    def __init__(self, trace=None): super().__init__(int); self.trace = trace
    def note(self, why, *what): self[why] += 1; self.trace and self.trace(why, *what)


metres = lambda p, q: math.hypot(p[0] - q[0], (p[1] - q[1]) * math.cos(math.radians(p[0]))) * 111195


# Bölgenin dosyasında adresi geçebilecek ülkeler; başka ülke yazan kayıt yanlış yere atılmıştır.
def near_countries(country):
    from regions import ALLIES
    return {country.upper(), *ALLIES.get(country, '').split()}


def gather(path, bounds, roads, fold, words, types, junk, count, countries=None, say=lambda *_: None, more=None, own=None, wide=()):
    """Adı ve türü işe yarayan kayıtlar ve adreslerinin yol ağıyla karşılaştırması: [(tür, ad, adres, enlem, boylam, güven, kent, aynı noktadaki yer sayısı, ülke, Foursquare'den mi)], [Doors.check sonucu]."""
    ready, stack, names, some = [], defaultdict(list), Known(fold), []
    raw = read(path, bounds)
    if own and raw: raw = [r for r, k in zip(raw, own(np.array([r[4] for r in raw]), np.array([r[5] for r in raw]))) if k]  # bölgenin kendi yerleri
    count['alınan'] = len(raw)
    told = Counter(r[9] for r in raw if r[9]); brands = {re.sub(r'[\W_]', '', b).lower(): b for b, n in told.items() if n >= 10 and 0 < sum(c.isalpha() for c in b) < 3 and any(c.isdigit() for c in b)}
    for name, basic, cat, sure, la, lo, address, town, country, brand, sources in raw:
        stack[round(la, 5), round(lo, 5)].append(name)
        if countries and country and country not in countries: count['başka ülke'] += 1; continue
        # Yalnız şirket sicilinden gelen kaydın çoğu tabelasız bir tüzel kişidir. Güveni yüksek olanı ise Meta'nınki kadar gerçek: OSM'deki lokanta, otel ve eczanelerle karşılaştırıldı (Berlin %51'e %51, Paris %55'e %55, Utrecht %65'e %69).
        if set(sources) <= {'Overture', 'Overture-signals', 'BrightQuery'}:
            if sure < .8: count['şirket sicili'] += 1; continue
            sure = .6
        kind, vague = FINE.get(cat) or KINDS.get(basic), False
        if not kind and not basic and sure >= OPEN: kind, vague = foursquare.guess(name, fold), sure < .8  # türü yazmıyor: adresi haritada doğrulanırsa alınır (bkz. places)
        if not kind: count['tür dışı'] += 1; continue
        # Zincirlerin listesinde ad şubenin yeridir ("Yeni Köyiçi Dalyan"); aranan, markadır.
        if brand and 'AllThePlaces' in sources and fold(brand) not in fold(name): name = brand
        some.append((kind, name, address, la, lo, sure, town, country, basic == 'atm', 'türsüz' if vague else False))
    if more:
        extra = foursquare.read(more, bounds, fold)
        if own and extra: extra = [r for r, k in zip(extra, own(np.array([r[3] for r in extra]), np.array([r[4] for r in extra]))) if k]
        count["Foursquare'den"] = len(extra)
        for kind, name, address, la, lo, sure, town, country in extra:
            if countries and country and country not in countries: count['başka ülke'] += 1; continue
            stack[round(la, 5), round(lo, 5)].append(name); some.append((kind, name, address, la, lo, sure, town, country, False, True))
    def crowd(at):
        """Aynı noktadaki ayrı yerlerin sayısı; bir yerin iki kaydı bir sayılır."""
        here = stack[at]
        if isinstance(here, list):
            cores = []
            for core in (names.shape(n)[1] for n in here[:200]):
                if not any(core <= c or c <= core for c in cores): cores.append(core)
            here = stack[at] = 1 if len(here) == 1 else len(cores)
        return here
    for kind, name, address, la, lo, sure, town, country, atm, loose in some:
        name = tidy(name, country == 'TR', brands)
        if not name or junk.fullmatch(fold(name)): count['ad değil'] += 1; continue
        # Adı yalnız kendi kentinin adı olan kayıt ("Bursa", "Paris") bir yer değil, kentin kendisine açılmış sayfadır; istasyonlar ise öyle anılır.
        # `wide`: illerin ve ülkenin adları; lokanta, otel ve dükkân onları gerçekten ad edinir ("Antalya", "Ankara").
        if kind != 'transit' and not atm and ((town and fold(name) == fold(town)) or (kind not in ('food', 'coffee', 'hotel', 'shop') and fold(name) in wide)): count['kent adı'] += 1; continue
        if atm and 'atm' not in fold(name): name += ' ATM'
        # Bankamatik, içinde durduğu yerin türüyle yazılmış olabilir: istasyondaki "Akbank ATM" yakıt arayana çıkmasın.
        if kind != 'bank' and re.search(r'\batm$|\bbankamatik\b', fold(name)): kind = 'bank'
        kind = plug.kind(kind, fold(name))
        if not kind: count['peron, kapı'] += 1; continue
        ready.append((kind, name, address, la, lo, sure, town or '', crowd((round(la, 5), round(lo, 5))), country, loose))
    say('hazır', len(ready))
    first = {'US', 'CA', 'GB', 'FR', 'IE', 'AU'}; groups = defaultdict(list)
    for i, r in enumerate(ready): groups[r[8] in first].append(i)
    checks = [None] * len(ready); judge = Doors(roads, words, types)
    for flag, who in groups.items():
        for i, c in zip(who, judge.check([ready[i][2:5] for i in who], flag)): checks[i] = c
    say('adresler', sum(c is not None for c in checks))
    return ready, checks


def places(path, bounds, roads, known, doors, fold, words, types, junk, countries=None, say=lambda *_: None, trace=None, ready=None, more=None, regions=None, rows=(), chains=None, halls=None, seek=None):
    """(OSM'de olmayan yerler: [(tür, ad, sokak, numara, enlem, boylam, ün, kent)], zaten olanlara eklenecekler: [(satır, ad, sokak, numara)], `rows` içinde çıkarılması gereken maketler).
    `regions` ve `rows` verilirse yanlış yere atılmış ünlü adlar da ayıklanır (bkz. strays). `doors(sokak, numara, enlem, boylam, metre)`: o kadar yakındaki OSM kapısının yeri ya da None. `known`: haritadaki yerler (Known); buradan eklenenlerin satırı -1, -2 … olur.
    `chains`: şube listesi elimizde olan zincirler (bkz. listed.Chains). `halls(enlem, boylam)`: nokta bir alışveriş merkezinin içinde mi. `seek(adres, kent, enlem, boylam, adres karşılaştırması)`: yazılı adresin kapısı (enlem, boylam, sokak, numara) ya da None."""
    count = Count(trace); ready, checks = ready or gather(path, bounds, roads, fold, words, types, junk, count, countries, say, more); out, merged, mates = [], [], defaultdict(list)
    for (_, _, _, la, lo, *_), c in zip(ready, checks):
        if c and c[2] and c[1] <= 60: mates[c[0], c[2]].append((la, lo))
    lost, models = strays(ready, rows, fold, regions) if regions else ({}, set())
    # Buradaki sınırlar, ülkede tek olan 27 bin adı OSM'deki yeriyle karşılaştırarak seçildi (Aralık 2026, Türkiye).
    for i, ((kind, name, address, la, lo, sure, town, stacked, country, loose), c) in enumerate(zip(ready, checks)):
        if i in lost: count.note(f'yanlış yerde: {lost[i]}', name, address, (la, lo)); continue
        # Zincirin kendi listesi elimizdeyse şubenin yeri de adresi de oradan gelir; o listede olmayan şube kapanmış ya da yanlış yere atılmıştır.
        mark = chains and chains.of(name, kind)
        branch = bool(mark) and not mark[1] and sure >= SURE and kind == 'bank' and re.search(r'\bsube|\bbranch\b', fold(name)) and chains.only_atm(mark[0], la, lo)  # yanında yalnız bankamatiği yazılı şube
        if mark and not branch and chains.twin(*mark, la, lo): count.note('listede var', name, address, (la, lo)); continue
        street, number, level = '', '', 0 if sure >= SURE else -1 if sure >= OPEN else CLOSED; near = c is not None and c[1] <= 150
        if mark and chains.complete(*mark, la, lo): level = CLOSED
        if loose == 'türsüz' and not near: count.note('türü ve yeri belirsiz', name, address, (la, lo)); continue
        if stacked > 1 and not (halls and halls(la, lo)):  # alışveriş merkezindeki dükkânların iğnesi aynı noktada olabilir
            # Kent ortasına toplu atılmış iğneler. Türkiye'de aynı noktada üç ayrı yer varsa onda dokuzu 200 metreden çok yanlış, iki yer varsa ve adres noktayı doğrulamıyorsa yarısı;
            # Avrupa'da ve ABD'de ise adresi doğrulanan yığının %8'i, adressizin %10-20'si yanlış (12 kentte OSM'deki yeriyle karşılaştırıldı).
            sound = near if country != 'TR' or stacked == 2 else near and c[2] and c[1] <= 60 and any(5 < metres((la, lo), p) < 60 for p in mates[c[0], c[2]])
            if not sound and (country == 'TR' or c or stacked > 4):
                # İğnesi kent ortasına atılmış ama adresi yazılı olan yer kapısına konur; adresi bulunamayan alınmaz.
                got = seek(address, town, la, lo, c) if seek and address else None
                if not got: count.note('yığılmış iğne', name, address, (la, lo), stacked); continue
                count.note('yığından kapısına', name, address, (la, lo), got[:2]); la, lo, street, number = got; c = None
            level = min(level, -1)
        if c:
            street, far, number = c; house = doors(street, number, la, lo, 150) if number and far <= 60 else None
            # Sokağında duran iğne, haritadaki kapısı biraz ötedeyse oraya konur. Daha uzaktaki kapı iğneden güvenilir değildir; komşular iğneyi doğruluyorsa da iğne kalır.
            if house and metres((la, lo), house) > 60 and sum(metres((la, lo), p) < 45 for p in mates[street, number]) < 2: count.note('kapısına taşındı', name, address, (la, lo), house); la, lo = house
            elif far > 150: street = number = ''; level = min(level, -1)  # aynı adlı sokak başka yerde: haritada bu sokağın adı eksik olabilir, iğne çoğunlukla doğrudur
            elif far > 60: number = ''  # iğne sokağın dibinde değilse numarası da bu nokta sayılmaz
        twin = None if branch else known.find(name, kind, la, lo, town, loose)
        if twin:
            count.note('zaten var', name, address, (la, lo))
            if level > CLOSED and metres((la, lo), twin[2:4]) < (250 if loose else 100): merged.append((twin[4], name, street, number))
            continue
        if branch: count['bankamatiğin yanındaki şube'] += 1
        known.add(name, kind, la, lo, town, -1 - len(out)); out.append((kind, name, street, number, la, lo, level, town)); count.note(f'eklenen {level}', name, address, (la, lo))
    say(dict(count), 'maket', len(models)); return out, merged, models


if __name__ == '__main__':
    from regions import boxes
    download(sys.argv[1], boxes(sys.argv[2:]))
