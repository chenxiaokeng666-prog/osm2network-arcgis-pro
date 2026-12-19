"""Fixed origin-destination (OD) benchmark for the driving network.

A benchmark file is a CSV of trips with an expected travel-time range each.
check() routes every trip on the edges built from an OSM extract and reports
route failures, trips outside their range and the drift of the median time
against the stored baseline. It runs without ArcGIS (numpy, plus scipy when
installed for speed), so CI can gate every change to the speed and access rules.

The router here is a plain shortest-time search on the built edges (one-way
aware, no turn delays or turn restrictions); it measures what the edge rules
produce. The expected ranges are a regression baseline from this router with
plausibility bounds, not ground truth: replace a range with measured drive
times when you have them (set source=measured). Never store times copied from
Google Maps or other commercial services: their terms forbid it.
"""
import csv
import heapq
import math
import random

import numpy as np

from . import edges as E

__all__ = ["DriveGraph", "generate", "check", "rebaseline", "read_csv", "write_csv", "summary_markdown",
           "COLUMNS", "DEFAULT_BANDS"]

COLUMNS = ("id", "band", "o_lon", "o_lat", "d_lon", "d_lat", "crow_km", "base_km", "base_min",
           "min_min", "max_min", "source", "note")
DEFAULT_BANDS = ((0.5, 3), (3, 10), (10, 30), (30, 100))
LOW, HIGH = 0.8, 1.25          # default range around the baseline time (log-symmetric)
SNAP_MAX_M = 300.0             # a trip end further than this from any driving road fails
_IDX = {n: i for i, n in enumerate(E.FIELD_NAMES)}


def _v(e, name):
    return e.values[_IDX[name]]


def crow_km(lon1, lat1, lon2, lat2):
    return E.haversine(lon1, lat1, lon2, lat2) / 1000.0


class DriveGraph(object):
    """Directed driving graph built from edges (run keep_largest_components first)."""

    def __init__(self, edges):
        node_ix, xy = {}, []
        src, dst, w, km = [], [], [], []

        def ix(node, coord):
            k = node_ix.get(node)
            if k is None:
                k = node_ix[node] = len(xy)
                xy.append(coord)
            return k

        for e in edges:
            if not _v(e, "car_ok") or not _v(e, "car_min") or e.ends is None:
                continue
            a = ix(e.ends[0], e.coords[0])
            b = ix(e.ends[1], e.coords[-1])
            d = _v(e, "oneway")
            t, k = float(_v(e, "car_min")), float(_v(e, "length_m")) / 1000.0
            if d in ("FT", "B"):
                src.append(a), dst.append(b), w.append(t), km.append(k)
            if d in ("TF", "B"):
                src.append(b), dst.append(a), w.append(t), km.append(k)
        self.n = len(xy)
        self.lon = np.array([p[0] for p in xy], float)
        self.lat = np.array([p[1] for p in xy], float)
        # keep the fastest of parallel edges between the same two nodes
        src, dst, w, km = (np.asarray(x) for x in (src, dst, w, km))
        if len(src):
            order = np.lexsort((w, dst, src))
            src, dst, w, km = src[order], dst[order], w[order], km[order]
            first = np.ones(len(src), bool)
            first[1:] = (src[1:] != src[:-1]) | (dst[1:] != dst[:-1])
            src, dst, w, km = src[first], dst[first], w[first], km[first]
        self.src, self.dst, self.w, self.km = src, dst, w, km
        self._km = {(int(a), int(b)): float(k) for a, b, k in zip(src, dst, km)}
        self._adj = None
        self._csr = None

    # ---- snapping
    def snap(self, lon, lat):
        """Nearest graph node to a point: (node index, distance in metres)."""
        kx = math.cos(math.radians(lat))
        d2 = ((self.lon - lon) * kx) ** 2 + (self.lat - lat) ** 2
        i = int(np.argmin(d2))
        return i, E.haversine(lon, lat, self.lon[i], self.lat[i])

    # ---- routing
    def _scipy(self):
        try:
            from scipy.sparse import csr_matrix
            from scipy.sparse.csgraph import dijkstra
        except ImportError:
            return None
        if self._csr is None:
            # a tiny epsilon keeps zero-time edges in the sparse matrix
            self._csr = csr_matrix((self.w + 1e-9, (self.src, self.dst)), shape=(self.n, self.n))
        return dijkstra

    def _heap(self, origin):
        if self._adj is None:
            self._adj = [[] for _ in range(self.n)]
            for a, b, t in zip(self.src.tolist(), self.dst.tolist(), self.w.tolist()):
                self._adj[a].append((b, t))
        dist = np.full(self.n, np.inf)
        pred = np.full(self.n, -9999, np.int64)
        dist[origin] = 0.0
        pq = [(0.0, origin)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u]:
                continue
            for v, t in self._adj[u]:
                nd = d + t
                if nd < dist[v]:
                    dist[v] = nd
                    pred[v] = u
                    heapq.heappush(pq, (nd, v))
        return dist, pred

    def route_many(self, pairs):
        """Shortest drive time for (origin node, destination node) pairs.

        Returns a list of (minutes, km); (None, None) when there is no route.
        """
        by_origin = {}
        for k, (o, d) in enumerate(pairs):
            by_origin.setdefault(o, []).append((k, d))
        out = [(None, None)] * len(pairs)
        origins = sorted(by_origin)
        dijkstra = self._scipy()
        chunk = 64
        for s in range(0, len(origins), chunk):
            block = origins[s:s + chunk]
            if dijkstra is not None:
                dist, pred = dijkstra(self._csr, directed=True, indices=block, return_predecessors=True)
            else:
                res = [self._heap(o) for o in block]
                dist = np.array([r[0] for r in res])
                pred = np.array([r[1] for r in res])
            for row, o in enumerate(block):
                for k, d in by_origin[o]:
                    t = dist[row, d]
                    if not np.isfinite(t):
                        continue
                    out[k] = (float(t), self._path_km(pred[row], o, d))
        return out

    def _path_km(self, pred, o, d):
        km, v = 0.0, d
        while v != o:
            u = int(pred[v])
            if u < 0:
                return None
            km += self._km[(u, v)]
            v = u
        return km


def _rows_with_nodes(graph, rows):
    pairs, snaps = [], []
    for r in rows:
        o, od = graph.snap(float(r["o_lon"]), float(r["o_lat"]))
        d, dd = graph.snap(float(r["d_lon"]), float(r["d_lat"]))
        pairs.append((o, d))
        snaps.append(max(od, dd))
    return pairs, snaps


def generate(graph, pairs=300, seed=1, bands=DEFAULT_BANDS, low=LOW, high=HIGH, max_tries=200000):
    """Pick random trips between graph nodes, stratified by straight-line distance.

    Returns CSV rows with baseline times and ranges [low x base, high x base].
    Bands that the area is too small to fill stay short.
    """
    rng = random.Random(seed)
    per_band = max(1, pairs // len(bands))
    picked = {b: [] for b in bands}
    for _ in range(max_tries):
        if all(len(v) >= per_band for v in picked.values()):
            break
        o, d = rng.randrange(graph.n), rng.randrange(graph.n)
        if o == d:
            continue
        km = crow_km(graph.lon[o], graph.lat[o], graph.lon[d], graph.lat[d])
        for b in bands:
            if b[0] <= km < b[1] and len(picked[b]) < per_band:
                picked[b].append((o, d, km))
                break
    rows = []
    for b in bands:
        for o, d, km in picked[b]:
            rows.append({"id": "", "band": "%g-%g km" % b, "o_lon": round(float(graph.lon[o]), 6),
                         "o_lat": round(float(graph.lat[o]), 6), "d_lon": round(float(graph.lon[d]), 6),
                         "d_lat": round(float(graph.lat[d]), 6), "crow_km": round(km, 3),
                         "source": "baseline", "note": ""})
    rebaseline(graph, rows, low, high, keep_measured=False)
    rows = [r for r in rows if r["base_min"] != ""]
    for k, r in enumerate(rows, 1):
        r["id"] = k
    return rows


def rebaseline(graph, rows, low=LOW, high=HIGH, keep_measured=True):
    """Recompute baseline times and ranges in place (after an intended rule change).

    Rows with source=measured keep their range; only base_min and base_km change.
    """
    pairs, _ = _rows_with_nodes(graph, rows)
    for r, (t, km) in zip(rows, graph.route_many(pairs)):
        if t is None:
            r["base_min"] = r["base_km"] = ""
            continue
        r["base_min"], r["base_km"] = round(t, 3), round(km, 3)
        if keep_measured and r.get("source") == "measured":
            continue
        r["min_min"], r["max_min"] = round(t * low, 3), round(t * high, 3)
    return rows


def check(graph, rows):
    """Route every trip. Returns (results, summary)."""
    pairs, snaps = _rows_with_nodes(graph, rows)
    results = []
    for r, (t, km), snap in zip(rows, graph.route_many(pairs), snaps):
        res = {"id": r["id"], "band": r["band"], "minutes": t, "km": km, "snap_m": round(snap, 1),
               "base_min": _f(r.get("base_min")), "min_min": _f(r.get("min_min")), "max_min": _f(r.get("max_min")),
               "note": r.get("note", "")}
        if snap > SNAP_MAX_M:
            res["status"] = "snap_too_far"
        elif t is None:
            res["status"] = "no_route"
        elif res["min_min"] is not None and t < res["min_min"]:
            res["status"] = "too_fast"
        elif res["max_min"] is not None and t > res["max_min"]:
            res["status"] = "too_slow"
        else:
            res["status"] = "ok"
        res["ratio"] = (t / res["base_min"]) if (t is not None and res["base_min"]) else None
        crow = _f(r.get("crow_km"))
        res["kph"] = (km / (t / 60.0)) if (t and km) else None
        res["circuity"] = (km / crow) if (km and crow and crow > 0.5) else None
        res["implausible"] = bool((res["kph"] is not None and not 5 <= res["kph"] <= 130)
                                  or (res["circuity"] is not None and res["circuity"] > 4))
        results.append(res)
    return results, summarize(results)


def summarize(results):
    n = len(results)
    failed = [r for r in results if r["status"] in ("no_route", "snap_too_far")]
    in_range = [r for r in results if r["status"] == "ok"]
    ratios = np.array([r["ratio"] for r in results if r["ratio"] is not None])
    implausible = [r for r in results if r.get("implausible")]
    s = {"trips": n, "failed": len(failed), "in_range_pct": round(100.0 * len(in_range) / n, 1) if n else 0.0,
         "too_fast": sum(r["status"] == "too_fast" for r in results),
         "too_slow": sum(r["status"] == "too_slow" for r in results),
         "median_ratio": round(float(np.median(ratios)), 4) if len(ratios) else None,
         "p10_ratio": round(float(np.percentile(ratios, 10)), 4) if len(ratios) else None,
         "p90_ratio": round(float(np.percentile(ratios, 90)), 4) if len(ratios) else None,
         "implausible": len(implausible), "bands": {}}
    for r in results:
        b = s["bands"].setdefault(r["band"], {"trips": 0, "ok": 0, "ratios": []})
        b["trips"] += 1
        b["ok"] += r["status"] == "ok"
        if r["ratio"] is not None:
            b["ratios"].append(r["ratio"])
    for b in s["bands"].values():
        b["median_ratio"] = round(float(np.median(b["ratios"])), 4) if b["ratios"] else None
        del b["ratios"]
    return s


def gate(summary, min_in_range=90.0, max_drift=0.03):
    """List of failure messages; empty when the benchmark passes."""
    errs = []
    if summary["failed"]:
        errs.append("%d trips found no route" % summary["failed"])
    if summary["in_range_pct"] < min_in_range:
        errs.append("only %.1f%% of trips are inside their expected range (need %.0f%%)"
                    % (summary["in_range_pct"], min_in_range))
    m = summary["median_ratio"]
    if m is not None and abs(m - 1.0) > max_drift:
        errs.append("median travel time moved %+.1f%% from the baseline (limit %.0f%%); if intended, "
                    "run tools/od_benchmark.py rebaseline and commit the new CSV" % ((m - 1) * 100, max_drift * 100))
    return errs


def summary_markdown(name, summary, results=None, worst=10):
    s = summary
    lines = ["### OD benchmark: %s" % name, "",
             "| Trips | Failed | In range % | Too fast | Too slow | Median ratio | P10-P90 | Implausible |",
             "|---|---|---|---|---|---|---|---|",
             "| %d | %d | %.1f | %d | %d | %s | %s-%s | %d |" % (
                 s["trips"], s["failed"], s["in_range_pct"], s["too_fast"], s["too_slow"],
                 s["median_ratio"], s["p10_ratio"], s["p90_ratio"], s["implausible"]), "",
             "| Band | Trips | In range | Median ratio |", "|---|---|---|---|"]
    for b, r in s["bands"].items():
        lines.append("| %s | %d | %d | %s |" % (b, r["trips"], r["ok"], r["median_ratio"]))
    if results:
        bad = sorted((r for r in results if r["status"] != "ok"),
                     key=lambda r: -abs(math.log(r["ratio"])) if r["ratio"] else -99)[:worst]
        odd = [r for r in results if r.get("implausible") and r not in bad][:worst]
        if bad or odd:
            lines += ["", "Trips outside their range, then implausible trips (speed outside 5-130 km/h or route "
                      "longer than 4 x the straight line; often a missing junction or a wrong one-way tag):", "",
                      "| Trip | Status | Minutes | Range | km | km/h | Route / straight line |",
                      "|---|---|---|---|---|---|---|"]
            for r in bad + odd:
                status = r["status"] if r["status"] != "ok" else "implausible"
                lines.append("| %s | %s | %s | %s-%s | %s | %s | %s |" % (
                    r["id"], status, _r(r["minutes"]), _r(r["min_min"]), _r(r["max_min"]),
                    _r(r["km"]), _r(r["kph"]), _r(r["circuity"])))
    return "\n".join(lines) + "\n"


def _f(x):
    try:
        return float(x) if x not in (None, "") else None
    except ValueError:
        return None


def _r(x):
    return "-" if x is None else "%.1f" % x


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if not (r.get("id") or "").startswith("#")]


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLUMNS})
