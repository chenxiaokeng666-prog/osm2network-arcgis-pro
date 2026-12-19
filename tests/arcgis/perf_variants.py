"""Make network variants for the solve benchmark and time them.

    propy tests/arcgis/perf_variants.py dissolve <network dataset> <out_folder> <label>
    propy tests/arcgis/perf_variants.py compact  <geodatabase>

dissolve runs Dissolve Network into <out_folder>/<label>_dissolved.gdb (the
tool needs another geodatabase) and builds the result, as the tool's help says.
compact runs Compact on a file geodatabase. Both print JSON with the times and
sizes.
"""
import json
import os
import sys
import time

import arcpy


def size_mb(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return round(total / 1e6, 1)


def count(nd):
    roads = os.path.join(os.path.dirname(nd), "Roads")
    return int(arcpy.management.GetCount(roads)[0]) if arcpy.Exists(roads) else None


def dissolve(nd, out_folder, label):
    arcpy.CheckOutExtension("Network")
    gdb = os.path.join(out_folder, label + "_dissolved.gdb")
    if arcpy.Exists(gdb):
        arcpy.management.Delete(gdb)
    arcpy.management.CreateFileGDB(out_folder, os.path.basename(gdb))
    t = time.perf_counter()
    arcpy.na.DissolveNetwork(nd, gdb)
    t_dissolve = time.perf_counter() - t
    out_nd = os.path.join(gdb, os.path.basename(os.path.dirname(nd)), os.path.basename(nd))
    t = time.perf_counter()
    res = arcpy.na.BuildNetwork(out_nd)
    t_build = time.perf_counter() - t
    warnings = [res.getMessage(i) for i in range(res.messageCount) if res.getSeverity(i) == 1]
    modes = sorted(arcpy.nax.GetTravelModes(out_nd).keys())
    return {"dissolved_nd": out_nd, "dissolve_s": round(t_dissolve, 2), "build_s": round(t_build, 2),
            "edges_before": count(nd), "edges_after": count(out_nd), "travel_modes": modes,
            "build_warnings": warnings[:10]}


def compact(gdb):
    before = size_mb(gdb)
    t = time.perf_counter()
    arcpy.management.Compact(gdb)
    return {"compact_s": round(time.perf_counter() - t, 2), "mb_before": before, "mb_after": size_mb(gdb)}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    if sys.argv[1] == "dissolve":
        out = dissolve(*sys.argv[2:5])
    else:
        out = compact(sys.argv[2])
    print(json.dumps(out, indent=2))
