"""Elektrikli araç şarjı ayrı bir türdür ('charge'): benzin arayana çıkmaz; adı yalnız "Iberdrola" ya da "Lidl" olan istasyonun da şarj istasyonu olduğu bilinir."""
import math, re
from collections import defaultdict

# Sade yazılmış (fold) ad şarj istasyonu olduğunu söylüyor mu? Uygulamadaki eşi: app/src/data/search.ts, PLUG.
PLUG = re.compile(r'sarj|charg|\blade(station|sa?eule|saule|punkt|park|stelle|stander|stasjon|infra|loesung|losung|netz|punkte)|\blaad(paal|palen|punt|station|plein)|laddst|laddplats|latausasema|latauspiste|lataus|ladowania|ladowarka|dobijec|nabije|nabija|incarcare|polnilnic|punionica|toltoallomas|toltopont|uzlades|laadimisjaam|ikrovimo'
                  r'|\b(bornes?( de)? (recharge|electrique)|bornes|irve|recharge|ricarica|colonnina|recarga|carregamento|carregador|(punto|estacion|punts?|puntos|estaciones) de c[aà]rr?ega|(punto|estacion)(e?s)? de carga|supercharger|supercargador|evgo|evbox|blink|ionity|fastned|allego|electrify|electra|izivia|freshmile|power ?dot|atlante|ewiva|be charge|instavolt|pod point|gridserve|osprey|bp pulse|aral pulse|mobilize|virta|kople|clever|spirii'
                  r'|greenway|wallbox|ubitricity|tesla|zes|trugo|voltrun|beefull|sharz|ovolt|otojet|otopriz|wat mobilite|e ?sarj|en yakit|fixcharge|zunder|wenea|enel x|plenitude|driveco|reveo|swtch|opconnect|semaconnect|\w+ ev|ev (point|hub|station|fast|power|network|connect)|emobility|e mobility|e mobilitat|elektromobil\w*)\b')
# Türü başka yazılmış kayıtta da (dükkân, büro, otopark) yanılmayacak kadar açık söz: "marş şarj dinamo" ya da "charger repair" değil.
SAYS = re.compile(r'\b(sarj istasyon\w*|sarj unitesi|arac sarj\w*|charging (station|point|hub)s?|(super|dc |ev |fast |rapid )chargers?|ladestation(en)?|ladesaulen?|ladepark|laadpa(al|len)|laadstations?|laadpunt(en)?|bornes? (de )?recharge|(puntos?|estacion(es)?) de (re)?carga|colonnina|stazione di ricarica|posto de carregamento|stacja ladowania|(dobijeci|nabijeci) stanice|nabijacia stanica|laddstation\w*|ladestasjon\w*|ladestander\w*|latausasema\w*|statie de incarcare|polnilnica)\b')
CYCLE = re.compile(r'\b(e ?-?bikes?|bikes?|bicycle\w*|bicikl\w*|bici\w*|velos?|fahrrad\w*|fiets\w*|pedelec\w*|cykel\w*|sykkel\w*|bisiklet\w*|rower\w*|scooters?|phones?|telefon|handy|mobile phone)\b')
CARS = ('socket:type2', 'socket:type2_cable', 'socket:type2_combo', 'socket:chademo', 'socket:type1', 'socket:type1_combo', 'socket:tesla_supercharger', 'socket:tesla_destination', 'socket:nacs')


def twice(rows, gone, fold):
    """Aynı yerin birden çok yazılmış şarj istasyonları: haritada her direk ayrı çizilir, kaynaklar da adını başka yazar. Çıkarılacak satırların sıraları."""
    mine = [(i, fold(r[1]).split()) for i, r in enumerate(rows) if r[0] == 'charge' and i not in gone]; grid, out = defaultdict(list), set()
    for i, words in sorted(mine, key=lambda e: (-rows[e[0]][6], -len(e[1]) if rows[e[0]][2][:1] != '|' else 0, e[0])):
        la, lo, sure = rows[i][4], rows[i][5], rows[i][6]; k = math.cos(math.radians(la)); a, b = int(la * 1000), int(lo * 700); hit = False
        for x in (a - 1, a, a + 1):
            for y in (b - 1, b, b + 1):
                for j, other in grid[x, y]:
                    d = math.hypot(la - rows[j][4], (lo - rows[j][5]) * k) * 111195
                    if d < 40 and sure < 0 or d < 70 and (words == other or (words and other and len(words[0]) > 2 and words[0] == other[0] and (d < 30 or set(words) <= set(other) or set(other) <= set(words)))): hit = True
        if hit: out.add(i)
        else: grid[a, b].append((i, words))
    return out


# Terminalin içindeki peron, kapı ve hat tabelası ("Terminal Peron 7", "Gate 33", "Gleis 4") gidilecek yer değildir; terminalin kendisini aşağı iter.
BAY = re.compile(r'(?:(?:bus |coach |train )?(?:terminal|otogar|station|istasyon)i? )?(?:peron|platform|plattform|gate|kapi|bay|stand|gleis|bahnsteig|steig|quai|voie|binario|anden|via|spoor|perron)(?: n[or])? ?\d{1,3} ?[a-z]?|\d{1,3} ?(?:nolu |numarali )?peron')


def kind(was, name):
    """Kaynağın türü ve sade adı → asıl türü; gidilecek yer değilse yok."""
    if was == 'transit' and BAY.fullmatch(name): return None
    if was == 'charge' or not was: return was
    if was == 'fuel': return 'charge' if PLUG.search(name) else was
    return 'charge' if was in ('shop', 'office', 'place', 'parking') and SAYS.search(name) and not CYCLE.search(name) else was


def shut(t, fold):
    """Haritadaki şarj noktası araba sürene kapalı mı? Bisiklet dolabı, site garajı, yalnız çalışanlara açık olan."""
    if t.get('amenity') != 'charging_station': return False
    if t.get('access') in ('private', 'no', 'permit', 'residents', 'employees', 'delivery') or t.get('motorcar') in ('no', 'private') or 'disused' in t or 'abandoned' in t: return True
    if t.get('motorcar') in ('yes', 'designated', 'permissive') or any(k in t for k in CARS): return False
    return any(t.get(k) in ('yes', 'designated') for k in ('bicycle', 'scooter', 'mofa', 'moped')) or bool(CYCLE.search(fold(' '.join(filter(None, (t.get('name'), t.get('brand'), t.get('operator')))))))
