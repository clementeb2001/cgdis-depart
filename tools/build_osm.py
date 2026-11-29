#!/usr/bin/env python3
"""Laedt OpenStreetMap-Daten (Overpass) fuer Luxemburg + Grenzregion und schreibt
   osm_roads.json.gz (Strassennetz im Spielformat) und osm_poi.json (Orte fuer Einsaetze).
   Aufruf: python3 tools/build_osm.py [--fake datei.json]  (--fake = Test ohne Netz)"""
import json, gzip, math, sys, time, random, urllib.request, urllib.parse, os

S, W, N, E = 49.30, 5.45, 50.25, 6.75            # Luxemburg + ca. 15-20 km Grenzregion
LU = (49.40, 5.70, 50.22, 6.57)                   # Bereich, in dem auch Wohnstrassen geladen werden
ENDPOINTS = ["https://overpass-api.de/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter",
             "https://overpass.private.coffee/api/interpreter"]
UA = {"User-Agent": "depart-luxemburg-pwa/1.0 (github.com/clementeb2001/cgdis-depart)"}

def overpass(q, tries=6):
    for t in range(tries):
        ep = ENDPOINTS[t % len(ENDPOINTS)]
        try:
            req = urllib.request.Request(ep, data=urllib.parse.urlencode({"data": q}).encode(), headers=UA)
            with urllib.request.urlopen(req, timeout=900) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print("Overpass-Fehler", ep, str(e)[:120], file=sys.stderr)
            time.sleep(15 + 10 * t)
    raise SystemExit("Overpass nicht erreichbar")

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

def fetch_roads(fake=None):
    ways = {}
    if fake:
        for w in fake["elements"]:
            if w.get("type") == "way": ways[w["id"]] = w
        return ways
    lat_s = [S + (N - S) * i / 4 for i in range(5)]
    lon_s = [W + (E - W) * i / 3 for i in range(4)]
    hw = "motorway|motorway_link|trunk|trunk_link|primary|primary_link|secondary|secondary_link|tertiary|tertiary_link|unclassified|living_street|residential"
    for i in range(4):
        for j in range(3):
            q = f'[out:json][timeout:900][maxsize:2000000000];way["highway"~"^({hw})$"]({lat_s[i]:.4f},{lon_s[j]:.4f},{lat_s[i+1]:.4f},{lon_s[j+1]:.4f});out tags geom;'
            print("Strassen-Kachel", i, j, flush=True)
            for w in overpass(q)["elements"]:
                if w.get("type") == "way" and w.get("geometry"): ways[w["id"]] = w
            time.sleep(5)
    return ways

def build_roads(ways):
    # Knoten (gerundete Koordinaten) und Nutzungszaehler
    use = {}
    segs = []
    for w in ways.values():
        g = w.get("geometry")
        if not g or len(g) < 2: continue
        t = w.get("tags", {})
        mid = g[len(g) // 2]
        cl = keep(t, mid["lat"], mid["lon"])
        if cl is None: continue
        pts = [(round(p["lat"], 6), round(p["lon"], 6)) for p in g]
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

def fetch_poi(fake=None):
    out = {}
    for cat, (sel, cap) in POI_Q.items():
        if fake is not None: els = fake.get("poi", {}).get(cat, []); 
        else:
            parts = sel.split(";")
            body = "".join(f"{p}({S},{W},{N},{E});" for p in parts)
            print("POI", cat, flush=True)
            els = overpass(f"[out:json][timeout:600];({body});out center tags;")["elements"]; time.sleep(4)
        pts = []
        for e in els:
            la = e.get("lat") or (e.get("center") or {}).get("lat"); lo = e.get("lon") or (e.get("center") or {}).get("lon")
            if la is None or lo is None: continue
            row = [round(la, 4), round(lo, 4)]
            if cat in NAMED and e.get("tags", {}).get("name"): row.append(e["tags"]["name"][:40])
            pts.append(row)
        if len(pts) > cap:
            random.Random(42).shuffle(pts); pts = pts[:cap]
        out[cat] = pts
    return out

if __name__ == "__main__":
    fake = None
    if "--fake" in sys.argv: fake = json.load(open(sys.argv[sys.argv.index("--fake") + 1]))
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "."
    roads = build_roads(fetch_roads(fake))
    with gzip.open(os.path.join(out, "osm_roads.json.gz"), "wt", compresslevel=9) as f: json.dump(roads, f, separators=(",", ":"))
    poi = fetch_poi(fake)
    json.dump(poi, open(os.path.join(out, "osm_poi.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print("Kanten", len(roads["E"]) // 5, "Knoten", len(roads["N"]) // 2, {k: len(v) for k, v in poi.items()})
