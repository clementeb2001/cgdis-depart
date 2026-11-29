#!/usr/bin/env python3
"""Baut aus Geofabrik-Auszuegen (siehe tools/fetch_osm.sh) zwei Dateien fuers Spiel:
   osm_roads.json.gz (Strassennetz im Spielformat) und osm_poi.json (Orte fuer Einsaetze).
   Aufruf: python3 tools/build_osm.py WORKDIR [OUTDIR]  (WORKDIR enthaelt roads.geojsonseq, poi.geojsonseq)"""
import json, gzip, math, sys, random, os

LU = (49.40, 5.70, 50.22, 6.57)     # in diesem Bereich werden auch Wohnstrassen uebernommen

def read_seq(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip("\x1e\n ")
            if not line: continue
            try: yield json.loads(line)
            except Exception: pass

# ---------------- Strassen ----------------
CLASS = {"motorway": 0, "motorway_link": 0, "trunk": 0, "trunk_link": 0,
         "primary": 1, "primary_link": 1, "secondary": 2, "secondary_link": 2,
         "tertiary": 3, "tertiary_link": 3, "unclassified": 4, "living_street": 5, "residential": 6}
DEFSP = {0: 110, 1: 70, 2: 70, 3: 50, 4: 50, 5: 20, 6: 30}

def lonx(lon): return round((lon * 71.682 - 405.83) * 100)
def laty(lat): return round((5578.05 - lat * 111.029) * 100)

def speed_of(tags, cl):
    ms = tags.get("maxspeed", "")
    try:
        v = int(''.join(c for c in ms.split()[0] if c.isdigit())) if ms else 0
    except Exception:
        v = 0
    return v if 5 <= v <= 155 else DEFSP[cl]

def keep(tags, lat, lon):
    cl = CLASS.get(tags.get("highway"))
    if cl is None: return None
    if tags.get("access") in ("private", "no") and cl >= 4: return None
    if cl >= 5 and not (LU[0] <= lat <= LU[2] and LU[1] <= lon <= LU[3]): return None
    return cl

def rdp(pts, eps):
    if len(pts) < 3: return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    d2 = dx * dx + dy * dy
    best, bi = -1, 0
    for i in range(1, len(pts) - 1):
        x0, y0 = pts[i]
        if d2 == 0: d = math.hypot(x0 - x1, y0 - y1)
        else: d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / math.sqrt(d2)
        if d > best: best, bi = d, i
    if best > eps:
        return rdp(pts[:bi + 1], eps)[:-1] + rdp(pts[bi:], eps)
    return [pts[0], pts[-1]]

def build_roads(feats):
    # Knoten = gerundete Koordinaten (gleiche Koordinate = gleicher Knoten); Nutzungszaehler
    use = {}
    segs = []
    for ft in feats:
        geo = ft.get("geometry") or {}
        if geo.get("type") != "LineString": continue
        g = geo["coordinates"]
        if len(g) < 2: continue
        t = ft.get("properties") or {}
        mid = g[len(g) // 2]
        cl = keep(t, mid[1], mid[0])
        if cl is None: continue
        pts = [(round(p[1], 6), round(p[0], 6)) for p in g]
        ow = 0
        if t.get("oneway") in ("yes", "1", "true") or t.get("junction") == "roundabout" or (t.get("highway") in ("motorway", "motorway_link") and t.get("oneway") != "no"): ow = 1
        elif t.get("oneway") == "-1": ow = 1; pts.reverse()
        sp = speed_of(t, cl)
        segs.append((pts, cl, ow, sp))
        for p in pts: use[p] = use.get(p, 0) + 1
        use[pts[0]] += 1; use[pts[-1]] += 1
    nid = {}; Nn = []; E = []; G = []
    def node(p):
        k = nid.get(p)
        if k is None:
            k = nid[p] = len(Nn) // 2; Nn.extend([lonx(p[1]), laty(p[0])])
        return k
    for pts, cl, ow, sp in segs:
        cut = [0] + [i for i in range(1, len(pts) - 1) if use[pts[i]] > 1] + [len(pts) - 1]
        for a, b in zip(cut, cut[1:]):
            part = pts[a:b + 1]
            if part[0] == part[-1] and len(part) < 3: continue
            xy = [(lonx(p[1]), laty(p[0])) for p in part]
            xy = rdp(xy, 0.5)          # ~5 m Toleranz (1 Einheit = 10 m)
            u, v = node(part[0]), node(part[-1])
            if u == v and len(xy) < 3: continue
            E.extend([u, v, cl | (min(31, round(sp / 5)) << 3) | (ow << 8), 0, 0])
            inner = xy[1:-1]; G.append(len(inner))
            px, py = xy[0]
            for (x, y) in inner:
                G.extend([x - px, y - py]); px, py = x, y
    return {"N": Nn, "E": E, "G": G}

# ---------------- Orte ----------------
POI_Q = {
 "apartments": ('nwr["building"="apartments"]', 9000), "house": ('nwr["building"~"^(house|detached|semidetached_house|terrace)$"]', 9000),
 "hotel": ('nwr["tourism"~"^(hotel|motel|hostel|guest_house)$"]', 3000), "school": ('nwr["amenity"~"^(school|kindergarten|college|university)$"]', 3000),
 "hospital": ('nwr["amenity"="hospital"]', 500), "nursing": ('nwr["amenity"="nursing_home"];nwr["social_facility"~"^(nursing_home|assisted_living)$"]', 800),
 "mall": ('nwr["shop"~"^(mall|supermarket|department_store)$"]', 3000), "industrial": ('nwr["building"~"^(industrial|warehouse|factory)$"];nwr["man_made"="works"]', 6000),
 "parking_multi": ('nwr["amenity"="parking"]["parking"="multi-storey"]', 800), "parking_ug": ('nwr["amenity"="parking"]["parking"="underground"]', 1500),
 "rail": ('nwr["railway"~"^(station|halt)$"]', 800), "tram": ('nwr["railway"="tram_stop"]', 300),
 "marina": ('nwr["leisure"~"^(marina|slipway)$"]', 300), "lake": ('nwr["natural"="water"]["water"~"^(lake|reservoir)$"]', 1500),
 "pond": ('nwr["natural"="water"]["water"="pond"]', 2500), "river": ('way["waterway"~"^(river|canal)$"]', 3000),
 "wind": ('nwr["generator:source"="wind"]', 400), "farm": ('nwr["building"~"^(barn|farm|stable|cowshed|farm_auxiliary)$"];nwr["landuse"="farmyard"]', 5000),
 "farmland": ('way["landuse"="farmland"]', 4000), "forest": ('way["natural"="wood"];way["landuse"="forest"]', 4000),
 "tower": ('nwr["man_made"~"^(tower|mast|communications_tower)$"]', 800), "construction": ('nwr["landuse"="construction"];nwr["building"="construction"]', 1500),
 "climb": ('nwr["sport"="climbing"];way["natural"="cliff"]', 800), "tunnel": ('way["highway"~"^(motorway|trunk|primary|secondary)$"]["tunnel"="yes"]', 400),
 "cycleway": ('way["highway"="cycleway"]', 5000), "icerink": ('nwr["leisure"="ice_rink"]', 100), "sport": ('nwr["leisure"~"^(pitch|sports_centre|stadium)$"]', 3000),
}
NAMED = {"hotel", "school", "hospital", "nursing", "mall"}

POI_RULES = {   # Kategorie -> Pruefung der Tags
 "apartments": lambda t: t.get("building") == "apartments",
 "hotel": lambda t: t.get("tourism") in ("hotel", "motel", "hostel", "guest_house"),
 "school": lambda t: t.get("amenity") in ("school", "kindergarten", "college", "university"),
 "hospital": lambda t: t.get("amenity") == "hospital",
 "nursing": lambda t: t.get("amenity") == "nursing_home" or t.get("social_facility") in ("nursing_home", "assisted_living"),
 "mall": lambda t: t.get("shop") in ("mall", "supermarket", "department_store"),
 "industrial": lambda t: t.get("building") in ("industrial", "warehouse", "factory") or t.get("man_made") == "works",
 "parking_multi": lambda t: t.get("amenity") == "parking" and t.get("parking") == "multi-storey",
 "parking_ug": lambda t: t.get("amenity") == "parking" and t.get("parking") == "underground",
 "rail": lambda t: t.get("railway") in ("station", "halt"),
 "tram": lambda t: t.get("railway") == "tram_stop",
 "marina": lambda t: t.get("leisure") in ("marina", "slipway"),
 "lake": lambda t: t.get("natural") == "water" and t.get("water") in ("lake", "reservoir"),
 "pond": lambda t: t.get("natural") == "water" and t.get("water") == "pond",
 "river": lambda t: t.get("waterway") in ("river", "canal"),
 "wind": lambda t: t.get("generator:source") == "wind",
 "farm": lambda t: t.get("building") in ("barn", "farm", "stable", "cowshed", "farm_auxiliary") or t.get("landuse") == "farmyard",
 "farmland": lambda t: t.get("landuse") == "farmland",
 "forest": lambda t: t.get("natural") == "wood" or t.get("landuse") == "forest",
 "tower": lambda t: t.get("man_made") in ("tower", "mast", "communications_tower"),
 "construction": lambda t: t.get("landuse") == "construction" or t.get("building") == "construction",
 "climb": lambda t: t.get("sport") == "climbing" or t.get("natural") == "cliff",
 "cycleway": lambda t: t.get("highway") == "cycleway",
 "icerink": lambda t: t.get("leisure") == "ice_rink",
 "sport": lambda t: t.get("leisure") in ("pitch", "sports_centre", "stadium"),
}
CAPS = {"apartments": 40000, "hotel": 3000, "school": 4000, "hospital": 500, "nursing": 1000, "mall": 3000, "industrial": 12000,
        "parking_multi": 1000, "parking_ug": 2000, "rail": 1000, "tram": 300, "marina": 400, "lake": 3000, "pond": 5000, "river": 4000,
        "wind": 1000, "farm": 9000, "farmland": 7000, "forest": 7000, "tower": 2000, "construction": 3000, "climb": 1500,
        "cycleway": 6000, "icerink": 100, "sport": 7000}
NAMED = {"hotel", "school", "hospital", "nursing", "mall"}

POI_RULES = {   # Kategorie -> Pruefung der Tags
 "apartments": lambda t: t.get("building") == "apartments",
 "hotel": lambda t: t.get("tourism") in ("hotel", "motel", "hostel", "guest_house"),
 "school": lambda t: t.get("amenity") in ("school", "kindergarten", "college", "university"),
 "hospital": lambda t: t.get("amenity") == "hospital",
 "nursing": lambda t: t.get("amenity") == "nursing_home" or t.get("social_facility") in ("nursing_home", "assisted_living"),
 "mall": lambda t: t.get("shop") in ("mall", "supermarket", "department_store"),
 "industrial": lambda t: t.get("building") in ("industrial", "warehouse", "factory") or t.get("man_made") == "works",
 "parking_multi": lambda t: t.get("amenity") == "parking" and t.get("parking") == "multi-storey",
 "parking_ug": lambda t: t.get("amenity") == "parking" and t.get("parking") == "underground",
 "rail": lambda t: t.get("railway") in ("station", "halt"),
 "tram": lambda t: t.get("railway") == "tram_stop",
 "marina": lambda t: t.get("leisure") in ("marina", "slipway"),
 "lake": lambda t: t.get("natural") == "water" and t.get("water") in ("lake", "reservoir"),
 "pond": lambda t: t.get("natural") == "water" and t.get("water") == "pond",
 "river": lambda t: t.get("waterway") in ("river", "canal"),
 "wind": lambda t: t.get("generator:source") == "wind",
 "farm": lambda t: t.get("building") in ("barn", "farm", "stable", "cowshed", "farm_auxiliary") or t.get("landuse") == "farmyard",
 "farmland": lambda t: t.get("landuse") == "farmland",
 "forest": lambda t: t.get("natural") == "wood" or t.get("landuse") == "forest",
 "tower": lambda t: t.get("man_made") in ("tower", "mast", "communications_tower"),
 "construction": lambda t: t.get("landuse") == "construction" or t.get("building") == "construction",
 "climb": lambda t: t.get("sport") == "climbing" or t.get("natural") == "cliff",
 "cycleway": lambda t: t.get("highway") == "cycleway",
 "icerink": lambda t: t.get("leisure") == "ice_rink",
 "sport": lambda t: t.get("leisure") in ("pitch", "sports_centre", "stadium"),
}
CAPS = {"apartments": 9000, "hotel": 3000, "school": 3000, "hospital": 500, "nursing": 800, "mall": 3000, "industrial": 6000,
        "parking_multi": 800, "parking_ug": 1500, "rail": 800, "tram": 300, "marina": 300, "lake": 1500, "pond": 2500, "river": 3000,
        "wind": 400, "farm": 5000, "farmland": 4000, "forest": 4000, "tower": 800, "construction": 1500, "climb": 800,
        "cycleway": 5000, "icerink": 100, "sport": 3000}
NAMED = {"hotel", "school", "hospital", "nursing", "mall"}

def centroid(geo):
    t, c = geo.get("type"), geo.get("coordinates")
    if t == "Point": return c[1], c[0]
    if t == "LineString": p = c[len(c) // 2]; return p[1], p[0]
    if t == "Polygon": ring = c[0]
    elif t == "MultiPolygon": ring = c[0][0]
    elif t == "MultiLineString": ring = c[0]
    else: return None
    xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
    return (min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2

def build_poi(feats):
    out = {k: [] for k in POI_RULES}
    for ft in feats:
        t = ft.get("properties") or {}
        c = centroid(ft.get("geometry") or {})
        if not c: continue
        for cat, rule in POI_RULES.items():
            if rule(t):
                row = [round(c[0], 4), round(c[1], 4)]
                if cat in NAMED and t.get("name"): row.append(t["name"][:40])
                out[cat].append(row)
    for cat, pts in out.items():
        if len(pts) > CAPS[cat]:
            random.Random(42).shuffle(pts); out[cat] = pts[:CAPS[cat]]
    return out

if __name__ == "__main__":
    work = sys.argv[1] if len(sys.argv) > 1 else "work"
    out = sys.argv[2] if len(sys.argv) > 2 else "."
    roads = build_roads(read_seq(os.path.join(work, "roads.geojsonseq")))
    with gzip.open(os.path.join(out, "osm_roads.json.gz"), "wt", compresslevel=9) as f: json.dump(roads, f, separators=(",", ":"))
    poi = build_poi(read_seq(os.path.join(work, "poi.geojsonseq")))
    json.dump(poi, open(os.path.join(out, "osm_poi.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print("Kanten", len(roads["E"]) // 5, "Knoten", len(roads["N"]) // 2, {k: len(v) for k, v in poi.items()})
