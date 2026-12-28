"""Haritada yeri çizilmiş ama adı yazılmamış yerler: benzinlik, eczane, cami, belediye binası, otopark. Adları bilinmez, ne oldukları yazılır.
Yakınında aynı işi yapan adlı bir yer varsa alınmaz: büyük olasılıkla odur. Uygulama bu genel adları kullanıcının diline çevirir (src/data/generic.ts, sırası aynı)."""
import math, re
from collections import defaultdict
import numpy as np, shapely

TYPES = 'fuel charge pharmacy hospital clinic dentist vet police fire hall court post library school kinder mosque church synagogue grave toilet atm bank taxi wash market bus ferry parking picnic camp view beach rest super store bakery repair'.split()
# Her dilde aynı sırayla; aramada bu sözcüklerle de bulunurlar. Virgülden sonrakiler yalnız aranır.
WORDS = {
    'en': 'Gas station|Charging station|Pharmacy|Hospital|Clinic|Dentist|Vet,veterinary|Police station|Fire station|Town hall,city hall|Courthouse|Post office|Library|School|Kindergarten|Mosque|Church|Synagogue|Cemetery|Restroom,toilet|ATM|Bank|Taxi stand|Car wash|Marketplace|Bus station|Ferry terminal|Parking|Picnic area|Campsite,campground|Viewpoint|Beach|Rest area|Supermarket|Convenience store|Bakery|Auto repair',
    'gb': 'Petrol station,fuel|Charging station|Pharmacy,chemist|Hospital|Clinic|Dentist|Vet,veterinary|Police station|Fire station|Town hall|Courthouse|Post office|Library|School|Nursery|Mosque|Church|Synagogue|Cemetery|Toilets,wc|ATM,cash machine|Bank|Taxi rank|Car wash|Marketplace|Bus station|Ferry terminal|Car park,parking|Picnic area|Campsite|Viewpoint|Beach|Rest area|Supermarket|Convenience store|Bakery|Car repair,garage',
    'tr': 'Benzinlik,benzin istasyonu,akaryakıt istasyonu|Şarj istasyonu|Eczane|Hastane|Klinik|Diş hekimi,dişçi|Veteriner|Karakol,polis merkezi|İtfaiye|Belediye binası|Adliye|Postane|Kütüphane|Okul|Anaokulu,kreş|Cami,camii,mescit|Kilise|Sinagog|Mezarlık,kabristan|Tuvalet,umumi tuvalet,wc|ATM,bankamatik|Banka|Taksi durağı|Oto yıkama|Pazar yeri|Otogar,terminal|İskele|Otopark|Piknik alanı|Kamp alanı|Seyir noktası|Plaj,sahil|Dinlenme tesisi|Süpermarket|Market,bakkal|Fırın,ekmek|Oto tamirci,oto servis',
    'de': 'Tankstelle|Ladestation|Apotheke|Krankenhaus|Klinik|Zahnarzt|Tierarzt|Polizei|Feuerwehr|Rathaus,gemeindeamt|Gericht|Post|Bibliothek,bucherei|Schule|Kindergarten,kita|Moschee|Kirche,kapelle|Synagoge|Friedhof|Toiletten,wc|Geldautomat|Bank|Taxistand|Waschanlage|Marktplatz|Busbahnhof|Fähranleger|Parkplatz,parkhaus|Picknickplatz|Campingplatz|Aussichtspunkt|Strand|Rastplatz,raststatte|Supermarkt|Laden|Bäckerei|Autowerkstatt',
    'fr': "Station-service,essence|Borne de recharge|Pharmacie|Hôpital|Clinique|Dentiste|Vétérinaire|Police,gendarmerie|Pompiers,caserne|Mairie,hotel de ville|Tribunal|Poste|Bibliothèque|École|École maternelle,creche|Mosquée|Église,chapelle|Synagogue|Cimetière|Toilettes,wc|Distributeur|Banque|Station de taxis|Station de lavage|Marché|Gare routière|Embarcadère|Parking|Aire de pique-nique|Camping|Point de vue|Plage|Aire de repos|Supermarché|Épicerie|Boulangerie|Garage",
    'es': 'Gasolinera|Punto de recarga|Farmacia|Hospital|Clínica|Dentista|Veterinario|Policía,guardia civil|Bomberos|Ayuntamiento|Juzgado|Correos|Biblioteca|Colegio,escuela|Guardería|Mezquita|Iglesia,ermita|Sinagoga|Cementerio|Aseos,wc|Cajero|Banco|Parada de taxis|Lavado de coches|Mercado|Estación de autobuses|Terminal de ferry|Aparcamiento,parking|Merendero|Camping|Mirador|Playa|Área de descanso|Supermercado|Tienda|Panadería|Taller',
    'it': 'Distributore,benzinaio|Colonnina di ricarica|Farmacia|Ospedale|Clinica|Dentista|Veterinario|Polizia,carabinieri|Vigili del fuoco|Municipio|Tribunale|Poste|Biblioteca|Scuola|Asilo|Moschea|Chiesa|Sinagoga|Cimitero|Bagni pubblici,wc|Bancomat|Banca|Taxi|Autolavaggio|Mercato|Autostazione|Imbarco traghetti|Parcheggio|Area picnic|Campeggio|Belvedere|Spiaggia|Area di sosta|Supermercato|Alimentari|Panificio|Autofficina',
    'pt': 'Posto de combustível,gasolina|Posto de carregamento|Farmácia|Hospital|Clínica|Dentista|Veterinário|Polícia,gnr|Bombeiros|Câmara municipal|Tribunal|Correios|Biblioteca|Escola|Jardim de infância|Mesquita|Igreja,capela|Sinagoga|Cemitério|Casa de banho,wc|Multibanco|Banco|Praça de táxis|Lavagem de carros|Mercado|Terminal rodoviário|Cais|Estacionamento,parque|Parque de merendas|Parque de campismo|Miradouro|Praia|Área de descanso|Supermercado|Mercearia|Padaria|Oficina',
    'nl': 'Tankstation|Laadpaal|Apotheek|Ziekenhuis|Kliniek|Tandarts|Dierenarts|Politie|Brandweer|Gemeentehuis,stadhuis|Rechtbank|Postkantoor|Bibliotheek|School|Kinderdagverblijf|Moskee|Kerk|Synagoge|Begraafplaats|Toilet,wc|Geldautomaat|Bank|Taxistandplaats|Autowasstraat|Markt|Busstation|Veerhaven|Parkeerplaats,parkeren|Picknickplaats|Camping|Uitzichtpunt|Strand|Verzorgingsplaats|Supermarkt|Winkel|Bakkerij|Autogarage',
    'pl': 'Stacja benzynowa,paliw|Stacja ładowania|Apteka|Szpital|Przychodnia|Dentysta|Weterynarz|Policja|Straż pożarna|Urząd gminy|Sąd|Poczta|Biblioteka|Szkoła|Przedszkole|Meczet|Kościół|Synagoga|Cmentarz|Toaleta,wc|Bankomat|Bank|Postój taksówek|Myjnia|Targowisko|Dworzec autobusowy|Przystań promowa|Parking|Miejsce piknikowe|Kemping|Punkt widokowy|Plaża|Miejsce obsługi podróżnych|Supermarket|Sklep spożywczy|Piekarnia|Warsztat samochodowy',
    'cs': 'Čerpací stanice,benzinka|Dobíjecí stanice|Lékárna|Nemocnice|Klinika|Zubař|Veterinář|Policie|Hasiči|Obecní úřad,radnice|Soud|Pošta|Knihovna|Škola|Mateřská škola|Mešita|Kostel,kaple|Synagoga|Hřbitov|Toalety,wc|Bankomat|Banka|Taxi|Myčka|Tržiště|Autobusové nádraží|Přívoz|Parkoviště|Piknikové místo|Kemp|Vyhlídka|Pláž|Odpočívadlo|Supermarket|Potraviny|Pekárna|Autoservis',
    'sk': 'Čerpacia stanica,benzinka|Nabíjacia stanica|Lekáreň|Nemocnica|Klinika|Zubár|Veterinár|Polícia|Hasiči|Obecný úrad|Súd|Pošta|Knižnica|Škola|Materská škola|Mešita|Kostol,kaplnka|Synagóga|Cintorín|Toalety,wc|Bankomat|Banka|Taxi|Autoumyváreň|Trhovisko|Autobusová stanica|Kompa|Parkovisko|Piknikové miesto|Kemp|Vyhliadka|Pláž|Odpočívadlo|Supermarket|Potraviny|Pekáreň|Autoservis',
    'hu': 'Benzinkút|Töltőállomás|Gyógyszertár,patika|Kórház|Rendelő|Fogorvos|Állatorvos|Rendőrség|Tűzoltóság|Polgármesteri hivatal,onkormanyzat|Bíróság|Posta|Könyvtár|Iskola|Óvoda|Mecset|Templom,kapolna|Zsinagóga|Temető|Nyilvános WC|Bankautomata|Bank|Taxiállomás|Autómosó|Piac|Autóbusz-állomás|Komp|Parkoló|Piknikezőhely|Kemping|Kilátó|Strand|Pihenőhely|Szupermarket|Élelmiszerbolt|Pékség|Autószerviz',
    'ro': 'Benzinărie|Stație de încărcare|Farmacie|Spital|Clinică|Dentist|Veterinar|Poliție|Pompieri|Primărie|Judecătorie|Poștă|Bibliotecă|Școală|Grădiniță|Moschee|Biserică|Sinagogă|Cimitir|Toaletă,wc|Bancomat|Bancă|Stație de taxi|Spălătorie auto|Piață|Autogară|Bac|Parcare|Loc de picnic|Camping|Belvedere|Plajă|Parcare de odihnă|Supermarket|Magazin alimentar|Brutărie|Service auto',
    'bg': 'Бензиностанция|Зарядна станция|Аптека|Болница|Клиника|Зъболекар|Ветеринар|Полиция|Пожарна|Община|Съд|Поща|Библиотека|Училище|Детска градина|Джамия|Църква|Синагога|Гробище|Тоалетна|Банкомат|Банка|Такси|Автомивка|Пазар|Автогара|Ферибот|Паркинг|Място за пикник|Къмпинг|Панорама|Плаж|Зона за отдих|Супермаркет|Магазин|Пекарна|Автосервиз',
    'el': 'Βενζινάδικο|Σταθμός φόρτισης|Φαρμακείο|Νοσοκομείο|Κλινική|Οδοντίατρος|Κτηνίατρος|Αστυνομία|Πυροσβεστική|Δημαρχείο|Δικαστήριο|Ταχυδρομείο|Βιβλιοθήκη|Σχολείο|Νηπιαγωγείο|Τζαμί|Εκκλησία|Συναγωγή|Νεκροταφείο|Τουαλέτες|ΑΤΜ|Τράπεζα|Ταξί|Πλυντήριο αυτοκινήτων|Λαϊκή αγορά|Σταθμός λεωφορείων|Λιμάνι|Πάρκινγκ|Χώρος πικνίκ|Κάμπινγκ|Θέα|Παραλία|Χώρος ανάπαυσης|Σούπερ μάρκετ|Μίνι μάρκετ|Φούρνος|Συνεργείο',
    'hr': 'Benzinska crpka,benzinska pumpa|Punionica|Ljekarna,apoteka|Bolnica|Klinika|Zubar|Veterinar|Policija|Vatrogasci|Općina,opstina|Sud|Pošta|Knjižnica,biblioteka|Škola|Dječji vrtić|Džamija|Crkva|Sinagoga|Groblje|WC,toalet|Bankomat|Banka|Taksi|Autopraonica|Tržnica,pijaca|Autobusni kolodvor,autobuska stanica|Trajekt|Parkiralište,parking|Izletište|Kamp|Vidikovac|Plaža|Odmorište|Supermarket|Trgovina,prodavnica|Pekara|Autoservis',
    'sr': 'Бензинска пумпа|Пуњач|Апотека|Болница|Клиника|Зубар|Ветеринар|Полиција|Ватрогасци|Општина|Суд|Пошта|Библиотека|Школа|Вртић|Џамија|Црква|Синагога|Гробље|Тоалет|Банкомат|Банка|Такси|Ауто перионица|Пијаца|Аутобуска станица|Скела|Паркинг|Излетиште|Камп|Видиковац|Плажа|Одмориште|Супермаркет|Продавница|Пекара|Ауто сервис',
    'sl': 'Bencinska črpalka|Polnilnica|Lekarna|Bolnišnica|Klinika|Zobozdravnik|Veterinar|Policija|Gasilci|Občina|Sodišče|Pošta|Knjižnica|Šola|Vrtec|Mošeja|Cerkev|Sinagoga|Pokopališče|Stranišče,wc|Bankomat|Banka|Taksi|Avtopralnica|Tržnica|Avtobusna postaja|Trajekt|Parkirišče|Piknik prostor|Kamp|Razgledišče|Plaža|Počivališče|Supermarket|Trgovina|Pekarna|Avtoservis',
    'sq': 'Karburant|Stacion karikimi|Farmaci|Spital|Klinikë|Dentist|Veteriner|Polici|Zjarrfikës|Bashkia,komuna|Gjykata|Posta|Biblioteka|Shkollë|Kopsht|Xhami|Kishë|Sinagogë|Varreza|Tualet|Bankomat|Bankë|Taksi|Lavazh|Treg|Stacion autobusi|Trageti|Parking|Vend pikniku|Kamping|Pamje|Plazh|Pushimore|Supermarket|Market|Furrë buke|Servis auto',
    'mk': 'Бензинска пумпа|Станица за полнење|Аптека|Болница|Клиника|Забар|Ветеринар|Полиција|Пожарна|Општина|Суд|Пошта|Библиотека|Училиште|Градинка|Џамија|Црква|Синагога|Гробишта|Тоалет|Банкомат|Банка|Такси|Автопералница|Пазар|Автобуска станица|Траект|Паркинг|Излетиште|Камп|Видиковец|Плажа|Одмориште|Супермаркет|Продавница|Пекара|Автосервис',
    'uk': 'Автозаправка,азс|Зарядна станція|Аптека|Лікарня|Поліклініка|Стоматолог|Ветеринар|Поліція|Пожежна частина|Міська рада|Суд|Пошта|Бібліотека|Школа|Дитячий садок|Мечеть|Церква|Синагога|Кладовище|Туалет|Банкомат|Банк|Таксі|Автомийка|Ринок|Автовокзал|Пором|Парковка|Місце для пікніка|Кемпінг|Оглядовий майданчик|Пляж|Місце відпочинку|Супермаркет|Магазин|Пекарня|Автосервіс',
    'ru': 'Заправка,азс|Зарядная станция|Аптека|Больница|Поликлиника|Стоматолог|Ветеринар|Милиция,полиция|Пожарная часть|Администрация|Суд|Почта|Библиотека|Школа|Детский сад|Мечеть|Церковь|Синагога|Кладбище|Туалет|Банкомат|Банк|Такси|Автомойка|Рынок|Автовокзал|Паром|Парковка|Место для пикника|Кемпинг|Смотровая площадка|Пляж|Место отдыха|Супермаркет|Магазин|Пекарня|Автосервис',
    'ka': 'ბენზინგასამართი|დამტენი სადგური|აფთიაქი|საავადმყოფო|კლინიკა|სტომატოლოგი|ვეტერინარი|პოლიცია|სახანძრო|მერია|სასამართლო|ფოსტა|ბიბლიოთეკა|სკოლა|საბავშვო ბაღი|მეჩეთი|ეკლესია|სინაგოგა|სასაფლაო|ტუალეტი|ბანკომატი|ბანკი|ტაქსი|ავტოსამრეცხაო|ბაზარი|ავტოსადგური|ბორანი|პარკინგი|პიკნიკის ადგილი|კემპინგი|ხედი|პლაჟი|დასასვენებელი|სუპერმარკეტი|მაღაზია|თონე|ავტოსერვისი',
    'lt': 'Degalinė|Įkrovimo stotelė|Vaistinė|Ligoninė|Klinika|Odontologas|Veterinaras|Policija|Gaisrinė|Savivaldybė|Teismas|Paštas|Biblioteka|Mokykla|Darželis|Mečetė|Bažnyčia|Sinagoga|Kapinės|Tualetas,wc|Bankomatas|Bankas|Taksi|Automobilių plovykla|Turgus|Autobusų stotis|Keltas|Stovėjimo aikštelė|Poilsiavietė|Kempingas|Apžvalgos aikštelė|Paplūdimys|Poilsio aikštelė|Prekybos centras|Parduotuvė|Kepykla|Autoservisas',
    'lv': 'Degvielas uzpildes stacija,degviela|Uzlādes stacija|Aptieka|Slimnīca|Klīnika|Zobārsts|Veterinārārsts|Policija|Ugunsdzēsēji|Pašvaldība|Tiesa|Pasts|Bibliotēka|Skola|Bērnudārzs|Mošeja|Baznīca|Sinagoga|Kapsēta,kapi|Tualete,wc|Bankomāts|Banka|Taksometrs|Automazgātava|Tirgus|Autoosta|Prāmis|Stāvvieta|Piknika vieta|Kempings|Skatu laukums|Pludmale|Atpūtas vieta|Lielveikals|Veikals|Maizes ceptuve|Autoserviss',
    'et': 'Bensiinijaam,tankla|Laadimisjaam|Apteek|Haigla|Kliinik|Hambaarst|Loomaarst|Politsei|Päästekomando|Vallamaja|Kohus|Postkontor|Raamatukogu|Kool|Lasteaed|Mošee|Kirik|Sünagoog|Kalmistu|Tualett,wc|Pangaautomaat|Pank|Takso|Autopesula|Turg|Bussijaam|Praam|Parkla|Piknikukoht|Kämping|Vaatekoht|Rand|Puhkekoht|Supermarket|Pood|Pagariäri|Autoremont',
    'fi': 'Huoltoasema,bensa|Latausasema|Apteekki|Sairaala|Terveysasema|Hammaslääkäri|Eläinlääkäri|Poliisi|Paloasema|Kunnantalo,kaupungintalo|Käräjäoikeus|Posti|Kirjasto|Koulu|Päiväkoti|Moskeija|Kirkko|Synagoga|Hautausmaa|WC,vessa|Pankkiautomaatti|Pankki|Taksiasema|Autopesu|Tori|Linja-autoasema|Lauttaranta|Pysäköinti,parkkipaikka|Piknikpaikka|Leirintäalue|Näköalapaikka|Uimaranta|Levähdysalue|Supermarket|Lähikauppa|Leipomo|Autokorjaamo',
    'sv': 'Bensinstation|Laddstation|Apotek|Sjukhus|Vårdcentral|Tandläkare|Veterinär|Polis|Brandstation|Kommunhus|Tingsrätt|Postkontor|Bibliotek|Skola|Förskola|Moské|Kyrka|Synagoga|Kyrkogård|Toalett,wc|Bankomat|Bank|Taxi|Biltvätt|Torg|Busstation|Färjeläge|Parkering|Picknickplats|Camping|Utsiktsplats|Badplats,strand|Rastplats|Stormarknad|Närbutik|Bageri|Bilverkstad',
    'no': 'Bensinstasjon|Ladestasjon|Apotek|Sykehus|Legekontor|Tannlege|Veterinær|Politi|Brannstasjon|Rådhus|Tingrett|Postkontor|Bibliotek|Skole|Barnehage|Moské|Kirke|Synagoge|Kirkegård,gravlund|Toalett,wc|Minibank|Bank|Taxiholdeplass|Bilvask|Torg|Busstasjon|Fergekai|Parkering|Piknikplass|Campingplass|Utsiktspunkt|Badestrand|Rasteplass|Supermarked|Nærbutikk|Bakeri|Bilverksted',
    'da': 'Tankstation|Ladestation|Apotek|Hospital|Lægehus|Tandlæge|Dyrlæge|Politi|Brandstation|Rådhus|Domhus|Posthus|Bibliotek|Skole|Børnehave|Moské|Kirke|Synagoge|Kirkegård|Toilet,wc|Pengeautomat|Bank|Taxiholdeplads|Bilvask|Torv|Busterminal|Færgehavn|Parkering|Picnicplads|Campingplads|Udsigtspunkt|Strand|Rasteplads|Supermarked|Købmand|Bageri|Autoværksted',
    'is': 'Bensínstöð|Hleðslustöð|Apótek|Sjúkrahús|Heilsugæsla|Tannlæknir|Dýralæknir|Lögregla|Slökkvistöð|Ráðhús|Dómstóll|Pósthús|Bókasafn|Skóli|Leikskóli|Moska|Kirkja|Samkunduhús|Kirkjugarður|Salerni,wc|Hraðbanki|Banki|Leigubílar|Bílaþvottur|Markaður|Umferðarmiðstöð|Ferja|Bílastæði|Nestisaðstaða|Tjaldsvæði|Útsýnisstaður|Strönd|Áningarstaður|Stórmarkaður|Verslun|Bakarí|Bílaverkstæði',
    'ca': 'Benzinera|Punt de recàrrega|Farmàcia|Hospital|Clínica|Dentista|Veterinari|Policia|Bombers|Ajuntament|Jutjat|Correus|Biblioteca|Escola|Llar d\'infants|Mesquita|Església|Sinagoga|Cementiri|Lavabos,wc|Caixer|Banc|Parada de taxis|Rentat de cotxes|Mercat|Estació d\'autobusos|Terminal de ferri|Aparcament|Àrea de pícnic|Càmping|Mirador|Platja|Àrea de descans|Supermercat|Botiga|Fleca,forn|Taller',
}
SPEAK = {'us': 'en', 'pr': 'en es', 'vi': 'en', 'ca': 'en fr', 'gb': 'gb', 'ie': 'gb', 'gg': 'gb', 'im': 'gb', 'mt': 'gb', 'tr': 'tr', 'de': 'de', 'at': 'de', 'li': 'de', 'ch': 'de fr it', 'lu': 'fr de', 'fr': 'fr', 'mc': 'fr', 'be': 'nl fr', 'nl': 'nl', 'es': 'es ca', 'ad': 'ca es',
         'it': 'it', 'pt': 'pt', 'pl': 'pl', 'cz': 'cs', 'sk': 'sk', 'hu': 'hu', 'ro': 'ro', 'md': 'ro ru', 'bg': 'bg', 'gr': 'el', 'cy': 'el tr', 'hr': 'hr', 'ba': 'hr sr', 'me': 'hr sr', 'rs': 'sr hr', 'xk': 'sq hr', 'si': 'sl', 'al': 'sq', 'mk': 'mk sq', 'ua': 'uk ru', 'by': 'ru', 'ge': 'ka',
         'lt': 'lt', 'lv': 'lv', 'ee': 'et', 'fi': 'fi sv', 'se': 'sv', 'no': 'no', 'dk': 'da', 'fo': 'da', 'is': 'is'}
AMERICA = {'us', 'pr', 'vi', 'ca'}

# Haritadaki etiket → tür
TAGS = {('amenity', a): b for a, b in dict(fuel='fuel', charging_station='charge', pharmacy='pharmacy', hospital='hospital', clinic='clinic', dentist='dentist', veterinary='vet', police='police', fire_station='fire', townhall='hall', courthouse='court', post_office='post', library='library', school='school',
        kindergarten='kinder', grave_yard='grave', toilets='toilet', atm='atm', bank='bank', taxi='taxi', car_wash='wash', marketplace='market', bus_station='bus', ferry_terminal='ferry', parking='parking').items()} | {
        ('landuse', 'cemetery'): 'grave', ('tourism', 'picnic_site'): 'picnic', ('tourism', 'camp_site'): 'camp', ('tourism', 'viewpoint'): 'view', ('natural', 'beach'): 'beach', ('highway', 'rest_area'): 'rest', ('highway', 'services'): 'rest',
        ('shop', 'supermarket'): 'super', ('shop', 'convenience'): 'store', ('shop', 'bakery'): 'bakery', ('shop', 'car_repair'): 'repair'}
KEYS = tuple(dict.fromkeys(k for k, _ in TAGS)); FAITH = {'muslim': 'mosque', 'christian': 'church', 'jewish': 'synagogue'}; CLOSED = {'private', 'no', 'permit', 'customers', 'residents', 'employees', 'delivery', 'military', 'members'}
KIND = {'fuel': 'fuel', 'charge': 'fuel', 'pharmacy': 'pharmacy', 'hospital': 'health', 'clinic': 'health', 'dentist': 'health', 'vet': 'health', 'post': 'post', 'library': 'library', 'school': 'school', 'kinder': 'school', 'atm': 'bank', 'bank': 'bank', 'bus': 'transit', 'ferry': 'transit', 'parking': 'parking', 'camp': 'place',
        'view': 'sight', 'beach': 'park', 'super': 'groceries', 'store': 'groceries', 'bakery': 'groceries', 'repair': 'shop'}  # ötekiler 'place'
# Adlı karşılığı: (türleri, metre). Türü yetmeyenlerde adında o işin sözcüğü aranır: (metre).
SAME = {'fuel': (('fuel',), 150), 'charge': (('fuel',), 60), 'pharmacy': (('pharmacy',), 70), 'hospital': (('health',), 200), 'clinic': (('health',), 80), 'dentist': (('health',), 40), 'vet': (('health',), 40), 'post': (('post',), 80), 'library': (('library',), 80), 'school': (('school',), 150), 'kinder': (('school',), 80),
        'church': (('place', 'sight'), 50), 'synagogue': (('place', 'sight'), 50), 'atm': (('bank',), 40), 'bank': (('bank',), 60), 'bus': (('transit',), 150), 'ferry': (('transit',), 150), 'parking': (('parking',), 60), 'camp': (('hotel',), 100), 'view': (('sight', 'park'), 60), 'rest': (('fuel',), 200), 'super': (('groceries',), 50),
        'store': (('groceries',), 50), 'bakery': (('groceries', 'coffee', 'food'), 35), 'repair': (('shop',), 25)}
SAID = {'police': 120, 'fire': 150, 'hall': 150, 'court': 150, 'mosque': 80, 'church': 80, 'synagogue': 80, 'grave': 300, 'toilet': 30, 'taxi': 60, 'wash': 60, 'market': 100, 'picnic': 100, 'camp': 150, 'beach': 250, 'rest': 250, 'bakery': 50, 'repair': 40, 'parking': 60}
MORE = {'mosque': 'cami|camii|mescit|mescid|masjid|islam', 'church': 'saint|sankt|kapel|chapel|parish', 'police': 'jandarma|emniyet|sheriff|carabinier|gendarm|guardia', 'fire': 'fire', 'hall': 'belediye|municipal|gemeinde|kommune|urzad|prefecture', 'market': 'pazar|bazaar|bazar', 'wash': 'yikama|wash|lavage|kuafor', 'repair': 'oto|auto|motor|garage|tamir|servis|lastik'}
PLUG = re.compile(r'sarj|charg|\blade|\blaad|laddst|latau|ladowan|nabij|incarc|polnil|\bbornes?\b|\birve\b|recarga|ricarica|colonnina|carregamento|\bev\b|ionity|fastned|allego|tesla|\bzes\b|trugo|voltrun|esarj|electrify|electra|powerdot|evbox|evgo|blink')


def what(t):
    """Adı olmayan nesne ne iş görür? Aranmayacak ya da herkese kapalı olansa None."""
    kind = next((TAGS[k, t[k]] for k in KEYS if k in t and (k, t[k]) in TAGS), None) or (FAITH.get(t.get('religion')) if t.get('amenity') == 'place_of_worship' else None)
    if not kind or t.get('access') in CLOSED or 'disused' in t or 'abandoned' in t: return None
    if kind == 'parking':
        # Site içi otoparkların çoğunda kime açık olduğu yazmaz: yalnız herkese açık olduğu anlaşılanlar alınır.
        if t.get('parking') in ('street_side', 'lane', 'on_kerb', 'half_on_kerb', 'carports', 'garage_boxes', 'sheds'): return None
        if not (t.get('access') in ('yes', 'public', 'permissive') or t.get('fee') not in (None, 'no') or 'park_ride' in t or (t.get('capacity') or '').isdigit() and int(t['capacity']) >= 20): return None
    return kind


def wide(kind, shape):
    """Çizilmiş alan aranacak büyüklükte mi? Birkaç mezarlık aile kabri ve kayalıkların arasındaki kum cebi atlanır."""
    least = {'beach': 120, 'grave': 35}.get(kind)
    if not least or len(shape) < 2: return True
    la, lo = zip(*shape); return math.hypot(max(la) - min(la), (max(lo) - min(lo)) * math.cos(math.radians(la[0]))) * 111195 >= least


def terms(country, fold):
    """Ülkede türlerin adı ve aranınca bulunacağı öteki sözcükler: {tür: (ad, sade sözcükler)}. Türkiye'de Türkçe, ötekilerde İngilizce yazılır."""
    shown = 'tr' if country == 'tr' else 'en' if country in AMERICA else 'gb'; out = {}
    for i, kind in enumerate(TYPES):
        name = WORDS[shown].split('|')[i].split(',')[0]; said = [w for l in dict.fromkeys([shown, *SPEAK.get(country, '').split(), 'gb', 'en', 'tr']) for w in WORDS[l].split('|')[i].split(',')[:3 if l in (shown, 'tr') else 2]]
        out[kind] = name, list(dict.fromkeys(w for w in map(fold, said) if w != fold(name)))[:7]
    return out


def fill(blank, rows, gone, country, fold, flat):
    """blank: [(tür, enlem, boylam, "sokak|numara", ün)] → haritaya eklenecek satırlar [(uygulamadaki tür, ad, adres, enlem, boylam, ün, öteki adlar)].
    Öteki kaynaklarda adı yalnız "Eczane", "Market" diye geçen yerler de adsız sayılır: satırları `gone` kümesine girer, adlı karşılıkları yoksa buradan geri gelir."""
    words = terms(country, fold); by, out, mine = defaultdict(list), [], defaultdict(list); blank = list(blank)
    bare = {fold(w): kind for l in ('gb', 'en', *SPEAK.get(country, '').split()) for kind, ws in zip(TYPES, WORDS[l].split('|')) for w in ws.split(',')}
    for i, r in enumerate(rows):
        kind = bare.get(fold(r[1]).strip()) if len(r[1]) < 30 and r[0] not in ('street', 'town') and i not in gone else None
        if kind and r[0] in ('place', 'office', KIND.get(kind), *SAME.get(kind, ((),))[0]):
            gone.add(i)
            if r[6] > -2: blank.append((kind, r[4], r[5], r[2], min(0, r[6])))
    for i, r in enumerate(rows):
        if r[0] not in ('street', 'town') and i not in gone: by[r[0]].append(i)
    spots = {k: (np.array(v), shapely.STRtree(shapely.points([flat(rows[i][4], rows[i][5]) for i in v]))) for k, v in by.items()}
    for b in blank: mine[b[0]].append(b)
    for kind, items in mine.items():
        items = sorted(set(items)); at = shapely.points([flat(b[1], b[2]) for b in items]); grow = np.array([1 / math.cos(math.radians(b[1])) for b in items]); taken = np.zeros(len(items), bool); i = TYPES.index(kind)
        speech = re.compile('|'.join([*sorted({re.escape(fold(w)) for l in WORDS.values() for w in l.split('|')[i].split(',') if len(w) > 3}, key=len, reverse=True), *filter(None, [MORE.get(kind)])]))
        def near(kinds, reach, fits):
            for k in kinds:
                if k not in spots: continue
                who, tree = spots[k]; a, b = tree.query(at, 'dwithin', distance=reach * grow)
                for x, y in zip(a.tolist(), b.tolist()):
                    if not taken[x] and fits(rows[who[y]][1]): taken[x] = True
        if kind in SAME: near(*SAME[kind], (lambda n: not PLUG.search(fold(n))) if kind in ('fuel', 'rest') else (lambda n: bool(PLUG.search(fold(n)))) if kind == 'charge' else lambda n: True)
        if kind in SAID: near(spots, SAID[kind], lambda n: bool(speech.search(fold(n))))
        # Aynı yer hem nokta hem alan çizilmiş olabilir
        reach = min(150, max(SAME.get(kind, ((), 0))[1], SAID.get(kind, 0)) or 40); a, b = shapely.STRtree(at).query(at, 'dwithin', distance=reach * grow); beside = defaultdict(list)
        for x, y in zip(a.tolist(), b.tolist()):
            if y < x: beside[x].append(y)
        name, more = words[kind]
        for x, (_, la, lo, address, level) in enumerate(items):
            if taken[x] or any(not taken[y] for y in beside.get(x, ())): taken[x] = True; continue
            out.append((KIND.get(kind, 'place'), name, address, la, lo, level, '|'.join(more)))
    return out
