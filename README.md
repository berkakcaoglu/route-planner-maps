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

The road tiles are built with [Valhalla](https://github.com/valhalla/valhalla). The data files in the releases are databases derived from OpenStreetMap and are available under the ODbL 1.0.

Branches of shops and banks in Türkiye come from [All the Places](https://www.alltheplaces.xyz) (CC0 1.0).

Public places in Bursa, Türkiye (`lists/tr/`) come from the open data portals of [Bursa Metropolitan Municipality](https://acikyesil.bursa.bel.tr) (mosques, markets, museums, culture centres; Ulusal Akıllı Şehir Açık Veri Platformu licence) and [Nilüfer Municipality](https://acikveri.nilufer.bel.tr) (parks, sports and social centres; [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), names shortened and addresses placed on the map), and from the service point pages of [BUSKİ](https://www.buski.gov.tr) and [BURFAŞ](https://www.burfas.com.tr). Each row names its source.

## How the files are made

Four GitHub Actions workflows, run in this order with the same Geofabrik day:

1. `cut` keeps only the roads of each region (release `cut-<day>`)
2. `roads` builds the routing tiles in blocks of 4 degrees
3. `places` builds the place, street and house number lists of each region
4. `join` checks that neighbouring blocks fit together, writes the index and publishes `maps-<day>`

`areas.json.gz` gives every region its own area, so each place comes from exactly one region. The scripts are in `packs/`; their comments are in Turkish.
