"""Turn OSM ways into routable network edges.

An ArcGIS network dataset with end-point connectivity needs every street split
wherever it meets another street. This module reads the ways, splits them at
every shared node, and computes per-mode travel times, without any ArcGIS
dependency (numpy only), so it can be tested anywhere.
"""
import math
import os

import numpy as np

from . import osmxml, pbf, rules

__all__ = ["Edge", "read_osm", "build_edges", "keep_largest_components", "FIELDS"]

# (name, arcpy field type, length, alias)
FIELDS = [
    ("osm_id", "DOUBLE", None, "OSM way id"),
    ("highway", "TEXT", 32, "Highway class"),
    ("name", "TEXT", 255, "Name"),
    ("ref", "TEXT", 64, "Road number"),
    ("oneway", "TEXT", 2, "Car direction (FT/TF/B)"),
    ("bike_oneway", "TEXT", 2, "Bicycle direction (FT/TF/B)"),
    ("maxspeed_kph", "DOUBLE", None, "Max speed (km/h)"),
    ("car_kph", "DOUBLE", None, "Car speed used (km/h)"),
    ("car_ok", "SHORT", None, "Car allowed"),
    ("foot_ok", "SHORT", None, "Walking allowed"),
    ("bike_ok", "SHORT", None, "Cycling allowed"),
    ("length_m", "DOUBLE", None, "Length (m)"),
    ("car_min", "DOUBLE", None, "Car time (min)"),
    ("walk_min", "DOUBLE", None, "Walk time (min)"),
    ("bike_min", "DOUBLE", None, "Bike time (min)"),
]
FIELD_NAMES = [f[0] for f in FIELDS]


class Edge(object):
    __slots__ = ("coords", "values", "ends")

    def __init__(self, coords, values, ends=None):
        self.coords = coords      # [(lon, lat), ...] in WGS84
        self.values = values      # tuple in FIELD_NAMES order
        self.ends = ends          # (first OSM node id, last OSM node id)


def _reader(path):
    ext = os.path.basename(path).lower()
    if ext.endswith(".pbf"):
        return pbf
    if ext.endswith(".osm") or ext.endswith(".xml"):
        return osmxml
    raise ValueError("unsupported input (use .osm.pbf or .osm): " + path)


def haversine(lon1, lat1, lon2, lat2):
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def read_osm(path, log=print):
    """Read routable ways and their node coordinates.

    Returns (ways, node_ids, lons, lats): ways is a list of (id, tags, refs);
    node arrays are sorted by id.
    """
    rd = _reader(path)
    ways = []
    for wid, tags, refs in rd.read_ways(path, rules.is_routable):
        ways.append((wid, {k: tags[k] for k in rules.TAGS if k in tags}, refs))
    log("routable ways: %d" % len(ways))
    if not ways:
        return ways, np.empty(0, np.int64), np.empty(0), np.empty(0)
    needed = np.unique(np.fromiter((r for _, _, refs in ways for r in refs), dtype=np.int64))
    ids_l, lon_l, lat_l = [], [], []
    for ids, lons, lats in rd.read_nodes(path):
        a = np.asarray(ids, dtype=np.int64)
        m = np.isin(a, needed, assume_unique=False)
        if m.any():
            ids_l.append(a[m])
            lon_l.append(np.asarray(lons)[m])
            lat_l.append(np.asarray(lats)[m])
    if ids_l:
        ids = np.concatenate(ids_l)
        order = np.argsort(ids, kind="stable")
        ids, lons, lats = ids[order], np.concatenate(lon_l)[order], np.concatenate(lat_l)[order]
    else:
        ids, lons, lats = np.empty(0, np.int64), np.empty(0), np.empty(0)
    log("nodes: %d needed, %d found" % (len(needed), len(ids)))
    return ways, ids, lons, lats


def build_edges(ways, ids, lons, lats, min_length=0.01):
    """Yield Edge objects, split at shared nodes, with per-mode times."""
    # how often each node is used: ends count twice so ways always split there
    all_refs = []
    for _, _, refs in ways:
        all_refs.extend(refs)
        all_refs.append(refs[0])
        all_refs.append(refs[-1])
    uniq, counts = np.unique(np.asarray(all_refs, dtype=np.int64), return_counts=True)

    def lookup(refs):
        r = np.asarray(refs, dtype=np.int64)
        pos = np.searchsorted(ids, r)
        pos[pos >= len(ids)] = 0
        found = ids[pos] == r if len(ids) else np.zeros(len(r), bool)
        cpos = np.searchsorted(uniq, r)
        return pos, found, counts[cpos]

    for wid, tags, refs in ways:
        if len(refs) < 2:
            continue
        pos, found, cnt = lookup(refs)
        car, foot, bike = rules.modes(tags)
        car_kph = rules.car_speed(tags) if car else 0
        ms = rules.parse_maxspeed(tags.get("maxspeed"))
        ow = rules.oneway(tags)
        bow = rules.oneway(tags, for_bike=True)
        seg, seg_ids = [], []
        n = len(refs)
        for i in range(n):
            if not found[i]:
                # missing node (clipped extract): end the current piece here
                if len(seg) >= 2:
                    yield from _emit(seg, seg_ids, wid, tags, car, foot, bike, car_kph, ms, ow, bow, min_length)
                seg, seg_ids = [], []
                continue
            seg.append((float(lons[pos[i]]), float(lats[pos[i]])))
            seg_ids.append(int(refs[i]))
            if i > 0 and cnt[i] >= 2 and len(seg) >= 2:
                yield from _emit(seg, seg_ids, wid, tags, car, foot, bike, car_kph, ms, ow, bow, min_length)
                seg, seg_ids = [seg[-1]], [seg_ids[-1]]
        if len(seg) >= 2:
            yield from _emit(seg, seg_ids, wid, tags, car, foot, bike, car_kph, ms, ow, bow, min_length)


def _emit(seg, seg_ids, wid, tags, car, foot, bike, car_kph, ms, ow, bow, min_length):
    length = 0.0
    for (x1, y1), (x2, y2) in zip(seg, seg[1:]):
        length += haversine(x1, y1, x2, y2)
    if length < min_length:      # duplicate nodes give zero-length edges, which fail the build
        return
    def minutes(kph):
        return round(length / 1000.0 / kph * 60.0, 6)
    values = (
        float(wid), tags.get("highway"), tags.get("name"), tags.get("ref"), ow, bow, ms,
        float(car_kph) if car else None,
        int(bool(car)), int(bool(foot)), int(bool(bike)),
        round(length, 3),
        minutes(car_kph) if car and car_kph else None,
        minutes(rules.WALK_SPEED) if foot else None,
        minutes(bike) if bike else None,
    )
    yield Edge(list(seg), values, (seg_ids[0], seg_ids[-1]))


# mode -> (allowed field, direction field or None, time field)
_MODE_COLUMNS = {
    "car": ("car_ok", "oneway", "car_min"),
    "foot": ("foot_ok", None, "walk_min"),
    "bike": ("bike_ok", "bike_oneway", "bike_min"),
}


def _strong_components(adj, nodes):
    """Strongly connected components of a directed graph (iterative Tarjan).

    adj maps node -> list of successor nodes. Returns a dict node -> component id.
    """
    index, low, comp = {}, {}, {}
    on_stack, stack = set(), []
    counter = 0
    n_comp = 0
    for root in nodes:
        if root in index:
            continue
        work = [(root, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on_stack.add(v)
            succ = adj.get(v, ())
            recurse = False
            while i < len(succ):
                w = succ[i]
                i += 1
                if w not in index:
                    work.append((v, i))
                    work.append((w, 0))
                    recurse = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            if recurse:
                continue
            if low[v] == index[v]:
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp[w] = n_comp
                    if w == v:
                        break
                n_comp += 1
            if work:
                u = work[-1][0]
                low[u] = min(low[u], low[v])
    return comp


def keep_largest_components(edges, log=print):
    """Close each mode on every edge outside that mode's largest component.

    A route can only be solved between two points that reach each other. OSM
    extracts are clipped at their boundary and contain private or isolated
    pieces (garages, ramps cut by the clip), which leave one-way traps and
    islands. For each mode this keeps the largest strongly connected component
    (direction aware for cars and bicycles) and marks every other edge as not
    allowed for that mode. Edges stay in the data. Returns the edge list.
    """
    edges = list(edges)
    idx = {n: k for k, n in enumerate(FIELD_NAMES)}
    for mode, (ok_f, dir_f, time_f) in _MODE_COLUMNS.items():
        ok_i, time_i = idx[ok_f], idx[time_f]
        dir_i = idx[dir_f] if dir_f else None
        adj = {}
        used = []
        for e in edges:
            if not e.values[ok_i] or e.ends is None:
                continue
            a, b = e.ends
            d = e.values[dir_i] if dir_i is not None else "B"
            if d in ("FT", "B"):
                adj.setdefault(a, []).append(b)
            if d in ("TF", "B"):
                adj.setdefault(b, []).append(a)
            adj.setdefault(a, [])
            adj.setdefault(b, [])
            used.append(e)
        if not used:
            continue
        comp = _strong_components(adj, list(adj))
        sizes = {}
        for e in used:
            a, b = e.ends
            if comp[a] == comp[b]:
                sizes[comp[a]] = sizes.get(comp[a], 0) + 1
        if not sizes:
            continue
        main = max(sizes, key=sizes.get)
        closed = 0
        for e in used:
            a, b = e.ends
            if comp[a] != main or comp[b] != main:
                v = list(e.values)
                v[ok_i] = 0
                v[time_i] = None
                e.values = tuple(v)
                closed += 1
        log("%s: kept %d edges in the largest connected network, closed %d outside it"
            % (mode, len(used) - closed, closed))
    return edges


def utm_epsg(lon, lat):
    """WGS 84 / UTM zone EPSG code for a point."""
    zone = int((lon + 180) // 6) + 1
    zone = min(max(zone, 1), 60)
    return (32600 if lat >= 0 else 32700) + zone
