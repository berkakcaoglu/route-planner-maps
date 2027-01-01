# route-planner-maps

Offline road tiles and place lists for a route planning app, built from open data. Two continents:

- **America**: United States (with Puerto Rico and the U.S. Virgin Islands) and Canada
- **Europe**: every European country except Russia, with the United Kingdom, Türkiye, Cyprus and Georgia

The files are attached to the [releases](../../releases). An app reads `world.json`, then `index.json.gz`, and fetches only the byte ranges it needs from the `.bin` files.

## Sources and licences

| Data | Source | Licence |
| --- | --- | --- |
| Roads, addresses, places | © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, extracts by [Geofabrik](https://download.geofabrik.de) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |
| Country borders, places | [Overture Maps Foundation](https://docs.overturemaps.org/attribution/) | ODbL 1.0 (divisions), CDLA Permissive 2.0 and Apache 2.0 (places) |
| Places | [Foursquare OS Places](https://docs.foursquare.com/data-products/docs/open-source-places-license) © Foursquare Labs, Inc. | Apache 2.0 |
| Museums, castles, ancient sites, monuments, parks | [Wikidata](https://www.wikidata.org) | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |

The road tiles are built with [Valhalla](https://github.com/valhalla/valhalla). The data files in the releases are databases derived from OpenStreetMap and are available under the ODbL 1.0.

Branches of shops, banks, hotels and other chains in all countries come from [All the Places](https://www.alltheplaces.xyz) (CC0 1.0), which reads the store lists on the chains' own sites.

Some of its lists are open registers with a licence of their own: public libraries, schools, museums, post offices and job centres of France (Licence Ouverte 2.0); schools and kindergartens of Norway (NLOD 2.0); filling stations (Ministero delle Imprese e del Made in Italy) of Italy ([IODL 2.0](https://www.dati.gov.it/content/italian-open-data-license-v20)); vehicle test stations, Bradford, Leeds and Wigan councils of the United Kingdom (OGL v3.0); libraries (Kirkanta), sports places (Lipas, University of Jyväskylä) and Helsinki service map of Finland, Discover Swiss (CC BY 4.0). Lists that ask to share alike are left out.

Places that none of the sources above has yet are added from official open registers (`packs/official.py`, release `lists`):

| Country | Register | Licence |
| --- | --- | --- |
| United Kingdom | [Food Hygiene Rating Scheme](https://ratings.food.gov.uk/open-data) of the Food Standards Agency, [care directory](https://www.cqc.org.uk/about-us/transparency/using-cqc-data) of the Care Quality Commission. Contains public sector information licensed under the Open Government Licence v3.0. | [OGL v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| France | [Sirene](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret/) and its [geolocation](https://www.data.gouv.fr/datasets/geolocalisation-des-etablissements-du-repertoire-sirene-pour-les-etudes-statistiques/) by INSEE, [charging points](https://www.data.gouv.fr/datasets/fichier-consolide-des-bornes-de-recharge-pour-vehicules-electriques/) by data.gouv.fr | [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/) |
| Germany | Ladesäulenregister, [Bundesnetzagentur.de](https://www.bundesnetzagentur.de/ladeinfrastruktur) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Norway | [Enhetsregisteret](https://data.brreg.no/enhetsregisteret/) by Brønnøysundregistrene, addresses © [Kartverket](https://www.kartverket.no) | [NLOD 2.0](https://data.norge.no/nlod/en/2.0), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Netherlands | [Charging points](https://opendata.ndw.nu) by NDW | CC0 1.0 |
| All other countries of Europe | Charging stations of [Open Charge Map](https://openchargemap.org) and its contributors, with the registers it passes on: NOBIL by Enova, the UK National Charge Point Registry (Open Government Licence), the Lithuanian Road Administration, Mobi.E, EVIO | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| United States, Canada | Factories: [Toxics Release Inventory](https://www.epa.gov/toxics-release-inventory-tri-program) of the EPA, [National Pollutant Release Inventory](https://www.canada.ca/en/services/environment/pollution-waste-management/national-pollutant-release-inventory.html) of Canada (Open Government Licence – Canada). Freight terminals, ferry terminals and truck parking: [National Transportation Atlas Database](https://geodata.bts.gov) of the BTS | Public domain, OGL Canada |
| United States, Canada | [FDIC](https://banks.data.fdic.gov) bank branches, [USDA](https://www.fns.usda.gov/snap/retailer-locator) SNAP retailers, [AFDC](https://afdc.energy.gov) charging stations, food service inspections of [New York State](https://health.data.ny.gov) and [New York City](https://opendata.cityofnewyork.us), business licences of the [City of Chicago](https://data.cityofchicago.org) | public domain and open data |
| Spain | [Census of premises](https://datos.madrid.es/dataset/200085-0-censo-locales) by Ayuntamiento de Madrid | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

Names were tidied, doubles merged, private persons left out and addresses placed on the map.

Driving speeds are not the posted limits but typical speeds per country, surroundings and road class, combined with the posted limit and the surface of each road (`packs/speeds.py`). The averages come from [OpenStreetMapSpeeds](https://github.com/OpenStreetMapSpeeds/schema) (MIT License, Copyright (c) 2021 OpenStreetMapSpeeds).

Public places in Bursa, Türkiye (`lists/tr/`) come from the open data portals of [Bursa Metropolitan Municipality](https://acikyesil.bursa.bel.tr) (mosques, markets, museums, culture centres; Ulusal Akıllı Şehir Açık Veri Platformu licence) and [Nilüfer Municipality](https://acikveri.nilufer.bel.tr) (parks, sports and social centres; [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), names shortened and addresses placed on the map), and from the service point pages of [BUSKİ](https://www.buski.gov.tr) and [BURFAŞ](https://www.burfas.com.tr). Each row names its source. Public places, pharmacies, health centres, taxi ranks, neighbourhood offices and public charging points in İstanbul and İzmir come from the open data portals of [İstanbul Metropolitan Municipality](https://data.ibb.gov.tr) and [İzmir Metropolitan Municipality](https://acikveri.bizizmir.com) (both [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); names were tidied, doubles merged and private persons left out). The files `acik-*.jsonl` come from the open data sets that municipalities of Türkiye publish on the national [open data platform](https://ulasav.csb.gov.tr) (Ulusal Akıllı Şehir Açık Veri Platformu licence): among others Ankara, Konya, Kocaeli, Trabzon, Sakarya, Balıkesir, Kayseri, Van, Kadıköy, Pendik, Eyüpsultan, Çorlu, Uşak and Afyonkarahisar, and [Sivas Municipality](https://acikveri.sivas.bel.tr) on its own portal ([open data licence](https://acikveri.sivas.bel.tr/license)) and [Küçükçekmece Municipality](https://acikveri.kucukcekmece.bel.tr) (CC BY 4.0); the publisher stands in `source` of each row, names were tidied and private persons left out.

`lists/seen/` holds single places outside Türkiye that were checked one by one; their name, address and position come from the open records listed above.

Other lists in the same folder hold only names, kinds and addresses that the institutions and companies publish about themselves: assembly areas (parks, squares, sports grounds) of Bursa Metropolitan Municipality, pharmacies from the duty pages of the [Bursa Chamber of Pharmacists](https://www.beo.org.tr/nobetci-eczaneler), [land registry](https://www.tkgm.gov.tr/tasra) and [tax](https://www.gib.gov.tr) offices of Türkiye, authorised service stations of the Ministry of Trade ([SERBİS](https://servis.ticaret.gov.tr)), member companies that organised industrial zones list on their own sites (name and address only), social service institutions ([aile.gov.tr](https://www.aile.gov.tr)), mufti offices ([diyanet.gov.tr](https://www.diyanet.gov.tr)), licensed hotels, guest houses and travel agencies from the provincial directorates of culture and tourism ([ktb.gov.tr](https://www.ktb.gov.tr)), [chambers of agriculture](https://www.tzob.org.tr/ziraat-odalari-iletisim-bilgileri/), bank branches from the [Banks Association of Türkiye](https://www.tbb.org.tr/banka-ve-sektor-bilgileri/banka-bilgileri/subeler), public libraries and museums of Bursa ([bursa.ktb.gov.tr](https://bursa.ktb.gov.tr)), public offices from the pages of the governors and district governors ([yalova.gov.tr](https://www.yalova.gov.tr) and others), [vehicle inspection stations](https://www.tuvturk.com.tr/istasyonlar/arac-muayene-istasyonlari), the member lists of Bursa's industrial zones ([BOSB](https://www.bosb.org.tr), [DOSAB](https://www.dosab.org.tr), [NOSAB](https://www.nosab.org.tr), [HOSAB](https://hosab.org.tr), [Kayapa](https://www.kayapaosb.org.tr), [Uludağ](https://uludagosb.tr)) health institutions from the provincial health directorates, public libraries of the [Ministry of Culture and Tourism](https://kygm.ktb.gov.tr), post offices of [PTT](https://www.ptt.gov.tr), district police offices from the provincial police sites, state dormitories of the [Ministry of Youth and Sports](https://kygm.gsb.gov.tr), branches of the [Turkish Red Crescent](https://www.kizilay.org.tr), and the branch lists that companies publish on their own sites (`source` in each row). Phone numbers and names of people are left out.

## How the files are made

GitHub Actions workflows, run in this order with the same Geofabrik day (`lists` collects the official registers and store lists, `links` connects long ferries between road blocks; `join` calls it when needed):

1. `cut` keeps only the roads of each region (release `cut-<day>`)
2. `roads` builds the routing tiles in blocks of 4 degrees
3. `places` builds the place, street and house number lists of each region
4. `join` checks that neighbouring blocks fit together, writes the index and publishes `maps-<day>`

`areas.json.gz` gives every region its own area, so each place comes from exactly one region. The scripts are in `packs/`; their comments are in Turkish.
