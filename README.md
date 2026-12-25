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
