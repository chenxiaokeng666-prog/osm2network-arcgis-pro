"""End-to-end test of historical traffic profiles in ArcGIS Pro.

    propy tests/arcgis/traffic_test.py <khobar.osm.pbf> <work_folder> [profile.csv]

Builds a network with the given traffic profile CSV (default tests/data/traffic_test.csv, an
artificial profile with speed factor 0.5 at 17:00 and free flow otherwise) and the Arab
Standard Time time zone, solves the 10-30 km trips of benchmarks/od/khobar.csv with the
Driving mode at 03:30 and 17:30 on a Sunday and without a time, runs Update OSM Network
Dataset, and solves again. Writes <work_folder>/traffic_result.json. Exit code 0 means pass.

Pass: at least 90% of trips solve; the median peak/night ratio is above 1.01 and at most the
ratio of the two hours in the CSV (turn delays are not scaled by traffic, so routes come out
a little below it); routes without a time (free flow) are never slower than at night; the
join table has rows after the update.
"""
import datetime
import json
import os
import sys

import arcpy

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)
from osm2network import arcgis_ops as A  # noqa: E402
from osm2network import odbench as B  # noqa: E402
from osm2network import template as T  # noqa: E402
from osm2network import traffic as TR  # noqa: E402

SUNDAY = datetime.date(2026, 12, 20)


def solve(nd, trips, when):
    route = arcpy.nax.Route(nd)
    route.travelMode = arcpy.nax.GetTravelModes(nd)["Driving"]
    if when is not None:
        route.timeOfDay = when
        route.timeZone = arcpy.nax.TimeZoneUsage.LocalTimeAtLocations
    wgs84 = arcpy.SpatialReference(4326)
    with route.insertCursor(arcpy.nax.RouteInputDataType.Stops, ["RouteName", "Sequence", "SHAPE@"]) as cur:
        for r in trips:
            for seq, (x, y) in ((1, (r["o_lon"], r["o_lat"])), (2, (r["d_lon"], r["d_lat"]))):
                cur.insertRow([str(r["id"]), seq, arcpy.PointGeometry(arcpy.Point(float(x), float(y)), wgs84)])
    res = route.solve()
    out = {}
    if res.solveSucceeded:
        with res.searchCursor(arcpy.nax.RouteOutputDataType.Routes, ["Name", "Total_Minutes"]) as cur:
            for name, minutes in cur:
                out[name] = minutes
    return out


TEST_CSV = os.path.join(REPO, "tests", "data", "traffic_test.csv")


def main(osm, work, csv_path=TEST_CSV):
    os.makedirs(work, exist_ok=True)
    gdb = os.path.join(work, "traffic.gdb")
    if arcpy.Exists(gdb):
        arcpy.management.Delete(gdb)
    arcpy.management.CreateFileGDB(work, "traffic.gdb")
    nd = A.complete(osm, gdb, speed_profile="Saudi Arabia", time_zone="Arab Standard Time", traffic=csv_path)
    trips = [r for r in B.read_csv(os.path.join(REPO, "benchmarks", "od", "khobar.csv")) if r["band"] == "10-30 km"][:30]
    result = {"has_traffic": A.has_traffic(gdb), "join_rows": int(arcpy.management.GetCount(
        os.path.join(gdb, T.TRAFFIC_JOIN_TABLE))[0])}
    sunday = TR.read_csv(csv_path)["Sunday"]
    expected = sunday[3] / sunday[17]          # (1 + c17 / 100) / (1 + c3 / 100)
    result["expected_peak_vs_night"] = float(expected)
    checks = []
    for label, path in (("create", nd), ("update", None)):
        if path is None:
            path = A.update_network(nd, osm, speed_profile="Saudi Arabia")
        night = solve(path, trips, datetime.datetime.combine(SUNDAY, datetime.time(3, 30)))
        peak = solve(path, trips, datetime.datetime.combine(SUNDAY, datetime.time(17, 30)))
        neutral = solve(path, trips, None)
        common = sorted(set(night) & set(peak) & set(neutral))
        ratios = sorted(peak[k] / night[k] for k in common)
        slower = sum(1 for k in common if neutral[k] > night[k] * 1.0001)
        med = ratios[len(ratios) // 2] if ratios else None
        result[label] = {"solved": len(common), "of": len(trips), "median_peak_vs_night": med,
                         "free_flow_slower_than_night": slower}
        checks += [len(common) >= 0.9 * len(trips), med is not None and 1.01 < med <= expected * 1.01,
                   slower == 0]
    result["join_rows_after_update"] = int(arcpy.management.GetCount(os.path.join(gdb, T.TRAFFIC_JOIN_TABLE))[0])
    checks.append(result["has_traffic"] and result["join_rows_after_update"] > 0)
    result["pass"] = all(checks)
    with open(os.path.join(work, "traffic_result.json"), "w") as f:
        json.dump(result, f, indent=1)
    print(json.dumps(result, indent=1))
    print("PASS" if result["pass"] else "FAIL")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
