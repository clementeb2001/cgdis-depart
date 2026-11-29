#!/usr/bin/env bash
# Laedt Geofabrik-Auszuege, schneidet Luxemburg + Grenzregion aus und exportiert Strassen und Orte (osmium-tool).
set -euo pipefail
mkdir -p work && cd work
BBOX="5.45,49.30,6.75,50.25"
for u in europe/luxembourg europe/belgium europe/france/lorraine europe/germany/rheinland-pfalz europe/germany/saarland; do
  f=$(basename "$u")-latest.osm.pbf
  echo "== $f"; curl -fL --retry 5 --retry-delay 10 -o "$f" "https://download.geofabrik.de/$u-latest.osm.pbf"
  osmium extract -b "$BBOX" -s simple --overwrite -o "r_$f" "$f"; rm -f "$f"
done
osmium merge --overwrite -o region.pbf r_*.pbf
osmium tags-filter --overwrite -o roads.pbf region.pbf w/highway=motorway,motorway_link,trunk,trunk_link,primary,primary_link,secondary,secondary_link,tertiary,tertiary_link,unclassified,living_street,residential
osmium export --overwrite -f geojsonseq --geometry-types=linestring -o roads.geojsonseq roads.pbf
osmium tags-filter --overwrite -o poi.pbf region.pbf nwr/building=apartments,industrial,warehouse,factory,barn,farm,stable,cowshed,farm_auxiliary,construction \
  nwr/tourism=hotel,motel,hostel,guest_house nwr/amenity=school,kindergarten,college,university,hospital,nursing_home,parking \
  nwr/social_facility=nursing_home,assisted_living nwr/shop=mall,supermarket,department_store nwr/man_made=works,tower,mast,communications_tower \
  nwr/railway=station,halt,tram_stop nwr/leisure=marina,slipway,ice_rink,pitch,sports_centre,stadium nwr/natural=water,wood,cliff \
  nwr/generator:source=wind nwr/landuse=farmyard,farmland,forest,construction nwr/sport=climbing w/waterway=river,canal w/highway=cycleway
osmium export --overwrite -f geojsonseq --geometry-types=point,polygon,linestring -o poi.geojsonseq poi.pbf
cd .. && python3 tools/build_osm.py work .
