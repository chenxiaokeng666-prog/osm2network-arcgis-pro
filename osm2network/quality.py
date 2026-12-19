"""Data-quality report for the roads in an OSM extract.

Measures what decides routing quality before any network is built: how much of
the driving network has names (Arabic and English), speed limits, lanes and
explicit one-way tags, how many islands and one-way traps each travel mode has,
and where road ends stop just short of another road ("near misses", usually a
missing junction). numpy only, so it runs in CI and in ArcGIS Pro.

The checks mirror the issue types that organised OSM editing teams fix in
Saudi Arabia (missing roads, isolated highways, crossings without a shared
node). See docs/quality-and-benchmark.md.
"""
import math

import numpy as np

from . import edges as E
from . import rules

__all__ = ["QUALITY_TAGS", "MAJOR", "build", "analyze", "to_markdown", "ISSUE_FIELDS"]

# extra OSM keys the report needs on top of rules.TAGS
QUALITY_TAGS = ("name:ar", "name:en", "lanes", "maxspeed:forward", "maxspeed:backward", "noexit")
# road classes where a missing speed limit, name or one-way tag matters most
MAJOR = ("motorway", "trunk", "primary", "secondary")
ISSUE_FIELDS = ("issue", "osm_id", "highway", "lon", "lat", "detail")

_IDX = {n: i for i, n in enumerate(E.FIELD_NAMES)}


def _v(e, name):
    return e.values[_IDX[name]]


def is_arabic(text):
    return bool(text) and any("\u0600" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" for ch in text)


def build(path, log=print):
    """Read an extract and return (edges, tags_by_way_id) ready for analyze()."""
    ways, ids, lons, lats = E.read_osm(path, log=log, extra_tags=QUALITY_TAGS)
    tags = {wid: t for wid, t, _ in ways}
    return list(E.build_edges(ways, ids, lons, lats)), tags


def _components(edges, mode):
    """(component of each node, edges usable by the mode) for one travel mode."""
    ok_f, dir_f, _ = E._MODE_COLUMNS[mode]
    adj, used = {}, []
    for e in edges:
        if not _v(e, ok_f) or e.ends is None:
            continue
        a, b = e.ends
        d = _v(e, dir_f) if dir_f else "B"
        adj.setdefault(a, [])
        adj.setdefault(b, [])
        if d in ("FT", "B"):
            adj[a].append(b)
        if d in ("TF", "B"):
            adj[b].append(a)
        used.append(e)
    return E._strong_components(adj, list(adj)), used


def _pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def analyze(edges, tags, near_miss_m=5.0, boundary_m=200.0, max_issues_per_type=5000):
    """Return (summary dict, list of issue dicts) for built edges.

    edges must come from build_edges (before keep_largest_components), tags maps
    OSM way id -> tags read with QUALITY_TAGS.
    """
    issues = []
    counts = {}

    def issue(kind, wid, hw, lon, lat, detail=""):
        counts[kind] = counts.get(kind, 0) + 1
        if counts[kind] <= max_issues_per_type:
            issues.append({"issue": kind, "osm_id": int(wid), "highway": hw, "lon": round(lon, 7),
                           "lat": round(lat, 7), "detail": detail})

    # ---- attribute coverage, weighted by length, on the driving network
    classes = {}
    total = {"km": 0.0, "named": 0.0, "name_ar": 0.0, "name_en": 0.0, "maxspeed": 0.0, "lanes": 0.0}
    major_oneway = [0.0, 0.0]   # km of divided-looking major roads, km with an explicit oneway tag
    flagged = set()
    for e in edges:
        if not _v(e, "car_ok"):
            continue
        wid = int(_v(e, "osm_id"))
        t = tags.get(wid, {})
        hw = t.get("highway", "")
        km = (_v(e, "length_m") or 0.0) / 1000.0
        name = t.get("name")
        has = {
            "named": bool(name or t.get("ref") or t.get("name:ar") or t.get("name:en")),
            "name_ar": bool(t.get("name:ar") or is_arabic(name)),
            "name_en": bool(t.get("name:en") or (name and not is_arabic(name))),
            "maxspeed": bool(rules.parse_maxspeed(t.get("maxspeed")) or t.get("maxspeed:forward")
                             or t.get("maxspeed:backward")),
            "lanes": bool(t.get("lanes")),
        }
        c = classes.setdefault(hw, {"km": 0.0, "named": 0.0, "name_ar": 0.0, "name_en": 0.0,
                                    "maxspeed": 0.0, "lanes": 0.0, "ways": set()})
        c["km"] += km
        c["ways"].add(wid)
        total["km"] += km
        for k, ok in has.items():
            if ok:
                c[k] += km
                total[k] += km
        if hw in MAJOR:
            major_oneway[0] += km
            if "oneway" in t or t.get("junction") in ("roundabout", "circular"):
                major_oneway[1] += km
            if wid not in flagged:
                lon, lat = e.coords[len(e.coords) // 2]
                if not has["maxspeed"]:
                    issue("major_no_maxspeed", wid, hw, lon, lat, "no maxspeed on a %s road" % hw)
                if not has["named"]:
                    issue("major_unnamed", wid, hw, lon, lat, "no name or ref on a %s road" % hw)
                flagged.add(wid)

    by_class = []
    for hw, c in sorted(classes.items(), key=lambda kv: -kv[1]["km"]):
        by_class.append({"highway": hw, "ways": len(c["ways"]), "km": round(c["km"], 2),
                         "named_pct": _pct(c["named"], c["km"]), "name_ar_pct": _pct(c["name_ar"], c["km"]),
                         "name_en_pct": _pct(c["name_en"], c["km"]), "maxspeed_pct": _pct(c["maxspeed"], c["km"]),
                         "lanes_pct": _pct(c["lanes"], c["km"])})

    # ---- connectivity per travel mode
    connectivity = {}
    for mode in ("car", "foot", "bike"):
        comp, used = _components(edges, mode)
        if not used:
            connectivity[mode] = {"edges": 0, "components": 0, "main_pct": 0.0, "outside_edges": 0, "outside_km": 0.0}
            continue
        sizes = {}
        for e in used:
            a, b = e.ends
            if comp[a] == comp[b]:
                sizes[comp[a]] = sizes.get(comp[a], 0) + 1
        main = max(sizes, key=sizes.get) if sizes else None
        out_e, out_km, seen = 0, 0.0, set()
        for e in used:
            a, b = e.ends
            if comp[a] != main or comp[b] != main:
                out_e += 1
                out_km += (_v(e, "length_m") or 0.0) / 1000.0
                wid = int(_v(e, "osm_id"))
                if mode == "car" and wid not in seen:
                    seen.add(wid)
                    lon, lat = e.coords[len(e.coords) // 2]
                    issue("car_island_or_trap", wid, _v(e, "highway"), lon, lat,
                          "cannot drive to and from the main network (island or one-way trap)")
        connectivity[mode] = {"edges": len(used), "components": len(sizes), "main_pct": _pct(len(used) - out_e, len(used)),
                              "outside_edges": out_e, "outside_km": round(out_km, 2)}

    # ---- dead ends and near misses on the driving network
    dead, near = _dead_ends(edges, tags, near_miss_m, boundary_m, issue)

    summary = {
        "car_km": round(total["km"], 2),
        "coverage_pct": {k: _pct(total[k], total["km"]) for k in ("named", "name_ar", "name_en", "maxspeed", "lanes")},
        "major_oneway_tagged_pct": _pct(major_oneway[1], major_oneway[0]),
        "by_class": by_class,
        "connectivity": connectivity,
        "dead_ends": dead,
        "near_misses": near,
        "issue_counts": counts,
    }
    return summary, issues


def _dead_ends(edges, tags, near_miss_m, boundary_m, issue):
    """Count car dead ends away from the extract boundary and flag near misses."""
    degree, where, owner = {}, {}, {}
    xs, ys = [], []
    for e in edges:
        if not _v(e, "car_ok") or e.ends is None:
            continue
        a, b = e.ends
        wid = int(_v(e, "osm_id"))
        for node, xy in ((a, e.coords[0]), (b, e.coords[-1])):
            degree[node] = degree.get(node, 0) + 1
            where[node] = xy
            owner.setdefault(node, set()).add(wid)
        for x, y in e.coords:
            xs.append(x)
            ys.append(y)
    if not xs:
        return 0, 0
    lon0, lat0 = float(np.mean(xs)), float(np.mean(ys))
    kx = 111320.0 * math.cos(math.radians(lat0))
    ky = 110540.0
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)

    # grid of every vertex of the driving network, keyed by cell, for the near-miss search
    cell = max(near_miss_m, 1.0)
    grid = {}
    for e in edges:
        if not _v(e, "car_ok"):
            continue
        wid = int(_v(e, "osm_id"))
        for x, y in e.coords:
            gx, gy = int((x - lon0) * kx // cell), int((y - lat0) * ky // cell)
            grid.setdefault((gx, gy), []).append((x, y, wid))

    dead = near = 0
    for node, d in degree.items():
        if d != 1:
            continue
        x, y = where[node]
        if ((x - minx) * kx < boundary_m or (maxx - x) * kx < boundary_m
                or (y - miny) * ky < boundary_m or (maxy - y) * ky < boundary_m):
            continue   # clipped by the extract boundary, not a real dead end
        wid = next(iter(owner[node]))
        t = tags.get(wid, {})
        if t.get("noexit") == "yes":
            continue
        dead += 1
        gx, gy = int((x - lon0) * kx // cell), int((y - lat0) * ky // cell)
        best = None
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for px, py, pw in grid.get((gx + i, gy + j), ()):
                    if pw in owner[node]:
                        continue
                    dm = math.hypot((px - x) * kx, (py - y) * ky)
                    if dm <= near_miss_m and (best is None or dm < best[0]):
                        best = (dm, pw)
        if best:
            near += 1
            issue("near_miss", wid, t.get("highway", ""), x, y,
                  "road ends %.1f m from way %d without a shared node" % (best[0], best[1]))
    return dead, near


def to_markdown(summary, title="OSM data-quality report"):
    """Readable report for a pull request comment, a CI summary or a file."""
    s = summary
    c = s["coverage_pct"]
    lines = ["# " + title, "",
             "Driving network: **%.1f km**." % s["car_km"], "",
             "| Coverage (share of driving km) | % |", "|---|---|",
             "| Named (name, ref, name:ar or name:en) | %.1f |" % c["named"],
             "| Arabic name (name:ar or Arabic name) | %.1f |" % c["name_ar"],
             "| English name (name:en or Latin name) | %.1f |" % c["name_en"],
             "| maxspeed | %.1f |" % c["maxspeed"],
             "| lanes | %.1f |" % c["lanes"],
             "| Explicit oneway on major roads | %.1f |" % s["major_oneway_tagged_pct"], "",
             "| Class | Ways | km | Named % | Arabic % | English % | maxspeed % | lanes % |",
             "|---|---|---|---|---|---|---|---|"]
    for r in s["by_class"]:
        lines.append("| %s | %d | %.1f | %.1f | %.1f | %.1f | %.1f | %.1f |" % (
            r["highway"], r["ways"], r["km"], r["named_pct"], r["name_ar_pct"], r["name_en_pct"],
            r["maxspeed_pct"], r["lanes_pct"]))
    lines += ["", "| Mode | Edges | Components | In main network % | Edges outside | km outside |",
              "|---|---|---|---|---|---|"]
    for m, r in s["connectivity"].items():
        lines.append("| %s | %d | %d | %.1f | %d | %.2f |" % (m, r["edges"], r["components"], r["main_pct"],
                                                           r["outside_edges"], r["outside_km"]))
    lines += ["", "Driving dead ends (away from the extract edge): %d. Near misses: %d." % (s["dead_ends"], s["near_misses"]),
              "", "| Issue | Count |", "|---|---|"]
    for k, n in sorted(s["issue_counts"].items()):
        lines.append("| %s | %d |" % (k, n))
    return "\n".join(lines) + "\n"
