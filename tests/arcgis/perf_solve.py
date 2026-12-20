"""Benchmark solve speed of Route, Closest Facility, Service Area and OD Cost Matrix.

Run with ArcGIS Pro's Python (propy.bat) on a machine with Network Analyst:

    propy tests/arcgis/perf_solve.py <network dataset> <od.csv> <out.json> [rounds] [requests] [only]

Each configuration is a solver plus documented arcpy.nax settings (travel mode
hierarchy, output shape, directions, route edges, search tolerance, polygon
detail, ...). Every request is solved the way a routing service solves one:
a new solver object on a network dataset layer opened once, a few input points,
one solve. Points come from the fixed OD benchmark CSV (benchmarks/od/), so runs
are repeatable. Configurations are interleaved over several rounds so that
caching and machine load affect them equally. The first request of the run is
reported as cold.

For each configuration the JSON gives the solve time percentiles (ms), the
failures, and for hierarchy runs how much longer the results are than the exact
(no hierarchy) results of the same requests.
"""
import csv
import json
import os
import statistics
import sys
import time

import arcpy

NAX = arcpy.nax
CUTOFFS = [5, 10, 15]


def enum(path):
    obj = NAX
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


# name -> (solver, settings, travel mode changes)
# settings values "enum:X.Y" are arcpy.nax enum members.
LEAN_ROUTE = {"returnRouteEdges": False, "returnRouteJunctions": False, "returnRouteTurns": False,
              "allowSaveRouteData": False, "allowSaveLayerFile": False}
CONFIGS = {
    # Route: 1 origin, 1 destination
    "route.default": ("route", {}, {}),
    "route.catalog_path": ("route", {}, {}),  # solver opened on the path, not the layer (doc tip)
    "route.lean": ("route", LEAN_ROUTE, {}),
    "route.lean_trueshape": ("route", dict(LEAN_ROUTE, routeShapeType="enum:RouteShapeType.TrueShape"), {}),
    "route.lean_noline": ("route", dict(LEAN_ROUTE, routeShapeType="enum:RouteShapeType.NoLine"), {}),
    "route.lean_directions": ("route", dict(LEAN_ROUTE, returnDirections=True), {}),
    "route.lean_tol500": ("route", dict(LEAN_ROUTE, searchTolerance=500), {}),
    "route.lean_simplify10": ("route", LEAN_ROUTE, {"simplificationTolerance": "10 Meters"}),
    "route.lean_hier": ("route", LEAN_ROUTE, {"useHierarchy": "USE_HIERARCHY"}),
    "route.lean_hier_directions": ("route", dict(LEAN_ROUTE, returnDirections=True),
                                   {"useHierarchy": "USE_HIERARCHY"}),
    # Closest facility: 1 incident, 10 facilities, find 1
    "cf.default": ("cf", {}, {}),
    "cf.lean": ("cf", LEAN_ROUTE, {}),
    "cf.lean_hier": ("cf", LEAN_ROUTE, {"useHierarchy": "USE_HIERARCHY"}),
    # Service area: 1 facility, 5/10/15 min
    "sa.default": ("sa", {}, {}),
    "sa.generalized": ("sa", {"polygonDetail": "enum:ServiceAreaPolygonDetail.Generalized"}, {}),
    "sa.high": ("sa", {"polygonDetail": "enum:ServiceAreaPolygonDetail.High"}, {}),
    "sa.dissolve": ("sa", {"geometryAtOverlap": "enum:ServiceAreaOverlapGeometry.Dissolve"}, {}),
    "sa.disks": ("sa", {"geometryAtCutoff": "enum:ServiceAreaPolygonCutoffGeometry.Disks"}, {}),
    "sa.hier": ("sa", {}, {"useHierarchy": "USE_HIERARCHY"}),
    "sa.generalized_hier": ("sa", {"polygonDetail": "enum:ServiceAreaPolygonDetail.Generalized"},
                            {"useHierarchy": "USE_HIERARCHY"}),
    # OD cost matrix: 25 x 25
    "od.default": ("od", {}, {}),
    "od.noline": ("od", {"lineShapeType": "enum:LineShapeType.NoLine"}, {}),
    "od.noline_hier": ("od", {"lineShapeType": "enum:LineShapeType.NoLine"}, {"useHierarchy": "USE_HIERARCHY"}),
}
EXACT_OF = {"route.lean_hier": "route.lean", "route.lean_hier_directions": "route.lean",
            "cf.lean_hier": "cf.lean", "od.noline_hier": "od.noline"}

SOLVERS = {
    "route": ("Route", [("RouteInputDataType.Stops", "o"), ("RouteInputDataType.Stops", "d")],
              "RouteOutputDataType.Routes"),
    "cf": ("ClosestFacility", [("ClosestFacilityInputDataType.Incidents", "o"),
                               ("ClosestFacilityInputDataType.Facilities", "f10")],
           "ClosestFacilityOutputDataType.Routes"),
    "sa": ("ServiceArea", [("ServiceAreaInputDataType.Facilities", "o")],
           "ServiceAreaOutputDataType.Polygons"),
    "od": ("OriginDestinationCostMatrix", [("OriginDestinationCostMatrixInputDataType.Origins", "o25"),
                                           ("OriginDestinationCostMatrixInputDataType.Destinations", "d25")],
           "OriginDestinationCostMatrixOutputDataType.Lines"),
}


def read_points(od_csv, sr):
    wgs = arcpy.SpatialReference(4326)
    rows = []
    with open(od_csv, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pts = []
            for x, y in ((r["o_lon"], r["o_lat"]), (r["d_lon"], r["d_lat"])):
                g = arcpy.PointGeometry(arcpy.Point(float(x), float(y)), wgs).projectAs(sr)
                pts.append((g.firstPoint.X, g.firstPoint.Y))
            rows.append(pts)
    return rows


def request_points(rows, k):
    """Input points of request k: o, d, 10 facilities and 25 x 25 OD points."""
    n = len(rows)
    o, d = rows[k % n]
    return {"o": [o], "d": [d],
            "f10": [rows[(k + 1 + j * 7) % n][1] for j in range(10)],
            "o25": [rows[(k + j * 3) % n][0] for j in range(25)],
            "d25": [rows[(k + 1 + j * 5) % n][1] for j in range(25)]}


def percentile(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    i = (len(xs) - 1) * p / 100.0
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def cost_field(fields):
    for f in ("Total_Minutes", "Total_Time", "Total_DriveTime", "ToBreak"):
        if f in fields:
            return f
    return None


class Bench:
    def __init__(self, nd, mode="Driving"):
        self.nd = nd
        t = time.perf_counter()
        self.layer = "perf_nd"
        NAX.MakeNetworkDatasetLayer(nd, self.layer)
        self.open_s = time.perf_counter() - t
        self.base_mode = NAX.GetTravelModes(self.layer)[mode]
        self.modes = {}

    def travel_mode(self, changes):
        key = json.dumps(changes, sort_keys=True)
        if key not in self.modes:
            tm = NAX.TravelMode(self.base_mode)
            for k, v in changes.items():
                setattr(tm, k, v)
            tm.name = "perf " + key
            self.modes[key] = tm
        return self.modes[key]

    def solve(self, name, pts):
        kind, settings, mode_changes = CONFIGS[name]
        cls, inputs, output = SOLVERS[kind]
        t0 = time.perf_counter()
        solver = getattr(NAX, cls)(self.nd if name == "route.catalog_path" else self.layer)
        solver.travelMode = self.travel_mode(mode_changes)
        if kind == "sa":
            solver.defaultImpedanceCutoffs = CUTOFFS
        if kind == "cf":
            solver.defaultTargetFacilityCount = 1
        for k, v in settings.items():
            if not hasattr(solver, k):
                continue  # e.g. ClosestFacility has no returnRouteEdges
            setattr(solver, k, enum(v[5:]) if isinstance(v, str) and v.startswith("enum:") else v)
        seq = {}
        for in_type, key in inputs:
            t = enum(in_type)
            fields = ["SHAPE@XY"] + (["RouteName", "Sequence"] if kind == "route" else [])
            with solver.insertCursor(t, fields) as cur:
                for xy in pts[key]:
                    seq[in_type] = seq.get(in_type, 0) + 1
                    cur.insertRow([xy] + (["r", seq[in_type]] if kind == "route" else []))
        t1 = time.perf_counter()
        res = solver.solve()
        t2 = time.perf_counter()
        ok = res.solveSucceeded
        cost = None
        n_out = 0
        if ok:
            out_t = enum(output)
            n_out = res.count(out_t)
            f = cost_field(res.fieldNames(out_t))
            if f and kind != "sa":
                with res.searchCursor(out_t, [f]) as cur:
                    cost = sum(r[0] or 0 for r in cur)
        t3 = time.perf_counter()
        return {"total_ms": (t3 - t0) * 1000, "solve_ms": (t2 - t1) * 1000, "ok": ok,
                "n_out": n_out, "cost": cost}


def main(nd, od_csv, out_json, rounds=3, requests=40, only=None):
    rounds, requests = int(rounds), int(requests)
    arcpy.CheckOutExtension("Network")
    names = [n for n in CONFIGS if not only or any(n.startswith(p) for p in only.split(","))]
    sr = arcpy.Describe(nd).spatialReference
    rows = read_points(od_csv, sr)
    t = time.perf_counter()
    b = Bench(nd)
    raw = {n: [] for n in names}
    cold = {}
    errors = {}
    for rnd in range(rounds):
        for n in names:
            if n in errors:
                continue
            for k in range(requests):
                try:
                    r = b.solve(n, request_points(rows, k))
                except Exception as e:  # noqa: BLE001
                    errors[n] = "%s: %s" % (type(e).__name__, str(e)[:300])
                    break
                r["k"] = k
                if n not in cold:
                    cold[n] = round(r["total_ms"], 1)
                    if rnd == 0 and k == 0:
                        continue  # the very first solve of a configuration is cold, not counted
                raw[n].append(r)
        print("round %d done (%.0f s)" % (rnd + 1, time.perf_counter() - t))

    summary = {}
    for n in names:
        rs = raw[n]
        if not rs:
            continue
        tot = [r["total_ms"] for r in rs]
        sol = [r["solve_ms"] for r in rs]
        s = {"n": len(rs), "failed": sum(not r["ok"] for r in rs), "cold_ms": cold.get(n),
             "p50_ms": round(percentile(tot, 50), 1), "p90_ms": round(percentile(tot, 90), 1),
             "p99_ms": round(percentile(tot, 99), 1), "mean_ms": round(statistics.mean(tot), 1),
             "solve_p50_ms": round(percentile(sol, 50), 1), "solve_p90_ms": round(percentile(sol, 90), 1)}
        exact = EXACT_OF.get(n)
        if exact and raw.get(exact):
            base = {}
            for r in raw[exact]:
                if r["ok"] and r["cost"]:
                    base[r["k"]] = r["cost"]
            ratios = [r["cost"] / base[r["k"]] for r in rs if r["ok"] and r["cost"] and r["k"] in base]
            if ratios:
                s["cost_vs_exact_mean"] = round(statistics.mean(ratios), 4)
                s["cost_vs_exact_p90"] = round(percentile(ratios, 90), 4)
                s["cost_vs_exact_max"] = round(max(ratios), 4)
                s["worse_than_exact_pct"] = round(100.0 * sum(x > 1.0005 for x in ratios) / len(ratios), 1)
        summary[n] = s
    result = {"network": os.path.basename(os.path.dirname(os.path.dirname(nd))),
              "arcgis_pro": arcpy.GetInstallInfo()["Version"],
              "edges": int(arcpy.management.GetCount(os.path.join(os.path.dirname(nd), "Roads"))[0])
              if arcpy.Exists(os.path.join(os.path.dirname(nd), "Roads")) else None,
              "rounds": rounds, "requests_per_round": requests, "open_layer_s": round(b.open_s, 2),
              "summary": summary, "errors": errors}
    with open(out_json, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(2)
    main(*sys.argv[1:])
