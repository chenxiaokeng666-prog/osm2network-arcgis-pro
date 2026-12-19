"""ArcGIS Pro operations used by the OSM2Network toolbox.

Each public function maps to one geoprocessing tool and can also be called
from a Python window or a standalone script run with ArcGIS Pro's Python.
"""
import os
import random
import tempfile
import time
import urllib.request

import arcpy
import numpy as np

from . import edges as E
from . import template as T

DEFAULT_FDS = "OSM"
DEFAULT_ROADS = "Roads"
DEFAULT_NETWORK = "OSM_ND"
TRAVEL_MODES = ("Driving", "Walking", "Cycling")
INDEXED = ("highway", "oneway", "bike_oneway", "car_ok", "foot_ok", "bike_ok")
_MODE_FIELD = {"Driving": "car_ok", "Walking": "foot_ok", "Cycling": "bike_ok"}


def _msg(text):
    arcpy.AddMessage(text)


def _progress(label):
    try:
        arcpy.SetProgressorLabel(label)
    except Exception:
        pass
    _msg(label)


# ---------------------------------------------------------------------------
# 1. Download
# ---------------------------------------------------------------------------

def download_extract(url, out_file):
    """Download an OSM extract (.osm.pbf or .osm) from a URL to a local file."""
    if not url.lower().startswith(("https://", "http://")):
        raise arcpy.ExecuteError("URL must start with https:// or http://")
    _progress("Downloading " + url)
    req = urllib.request.Request(url, headers={"User-Agent": "osm2network-arcgis-pro"})
    tmp = out_file + ".part"
    t = time.time()
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    os.replace(tmp, out_file)
    _msg("Saved %s (%.1f MB in %.0f s)" % (out_file, total / 1e6, time.time() - t))
    return out_file


# ---------------------------------------------------------------------------
# 2. Import
# ---------------------------------------------------------------------------

def _ensure_gdb(gdb):
    if arcpy.Exists(gdb):
        return gdb
    folder, name = os.path.split(gdb)
    if not name.lower().endswith(".gdb"):
        raise arcpy.ExecuteError("Output workspace must be a file geodatabase (.gdb)")
    arcpy.management.CreateFileGDB(folder or os.getcwd(), name)
    return gdb


def _write_edges_wgs84(ways, ids, lons, lats, keep_connected):
    """Split ways into edges and write them to a WGS 84 scratch feature class."""
    wgs84 = arcpy.SpatialReference(4326)
    scratch = arcpy.env.scratchGDB
    tmp_fc = arcpy.CreateUniqueName("osm_roads_wgs84", scratch)
    arcpy.management.CreateFeatureclass(scratch, os.path.basename(tmp_fc), "POLYLINE",
                                        spatial_reference=wgs84)
    for name, ftype, length, alias in E.FIELDS:
        arcpy.management.AddField(tmp_fc, name, ftype, field_length=length, field_alias=alias)

    _progress("Splitting ways at intersections and computing travel times")
    edge_list = E.build_edges(ways, ids, lons, lats)
    if keep_connected:
        _progress("Keeping the largest connected network for each travel mode")
        edge_list = E.keep_largest_components(edge_list, log=_msg)
    n = 0
    with arcpy.da.InsertCursor(tmp_fc, ["SHAPE@WKT"] + E.FIELD_NAMES) as cur:
        for e in edge_list:
            wkt = "LINESTRING (" + ", ".join("%.8f %.8f" % c for c in e.coords) + ")"
            cur.insertRow([wkt] + list(e.values))
            n += 1
    _msg("Edges: %d" % n)
    if n == 0:
        arcpy.management.Delete(tmp_fc)
        raise arcpy.ExecuteError("No network edges could be built from the OSM file")
    return tmp_fc


def import_osm(osm_file, gdb, fds_name=DEFAULT_FDS, roads_name=DEFAULT_ROADS,
               spatial_ref=None, overwrite=False, keep_connected=True):
    """Read an OSM file and write a routable road feature class.

    With keep_connected, each travel mode is closed on the edges outside its
    largest connected network (islands and one-way traps), so that any two
    points open to a mode can reach each other.

    Returns the path of the roads feature class.
    """
    t0 = time.time()
    _progress("Reading OSM ways and nodes")
    ways, ids, lons, lats = E.read_osm(osm_file, log=_msg)
    if not ways or not len(ids):
        raise arcpy.ExecuteError("No routable roads found in " + osm_file)

    if spatial_ref is None or not spatial_ref.name or spatial_ref.name == "Unknown":
        lon_c, lat_c = float(np.median(lons)), float(np.median(lats))
        spatial_ref = arcpy.SpatialReference(E.utm_epsg(lon_c, lat_c))
        _msg("Coordinate system: %s (picked from the data's center)" % spatial_ref.name)

    _ensure_gdb(gdb)
    fds = os.path.join(gdb, fds_name)
    roads = os.path.join(fds, roads_name)
    if arcpy.Exists(fds):
        if not overwrite:
            raise arcpy.ExecuteError("%s already exists. Turn on Overwrite or choose another name." % fds)
        arcpy.management.Delete(fds)
    if arcpy.Exists(os.path.join(gdb, roads_name)):
        # feature class names are unique across a whole geodatabase
        raise arcpy.ExecuteError("A feature class named %s already exists in %s. "
                                 "Use another geodatabase." % (roads_name, gdb))
    arcpy.management.CreateFeatureDataset(gdb, fds_name, spatial_ref)

    tmp_fc = _write_edges_wgs84(ways, ids, lons, lats, keep_connected)
    _progress("Projecting to %s" % spatial_ref.name)
    arcpy.management.Project(tmp_fc, roads, spatial_ref)
    arcpy.management.Delete(tmp_fc)
    _msg("Roads written to %s in %.1f s" % (roads, time.time() - t0))
    return roads


# ---------------------------------------------------------------------------
# 3. Indexes
# ---------------------------------------------------------------------------

def add_indexes(roads):
    """Add attribute indexes on the fields the network evaluators read."""
    have = {i.name.lower() for i in arcpy.ListIndexes(roads)}
    for f in INDEXED:
        name = "idx_" + f
        if name not in have:
            arcpy.management.AddIndex(roads, [f], name)
            _msg("Index " + name)
    return roads


# ---------------------------------------------------------------------------
# 4. Network dataset
# ---------------------------------------------------------------------------

def _check_na():
    if arcpy.CheckExtension("Network") != "Available":
        raise arcpy.ExecuteError("The Network Analyst extension is not available.")
    arcpy.CheckOutExtension("Network")


def _export_template(nd, base_xml):
    """Export the template of a plain network dataset.

    Inside a geoprocessing tool, Pro can export a stub template (only the
    dataset name, FullPropsRetrieved=false) for a network dataset created a
    moment earlier in the same process. Clearing the workspace cache makes Pro
    read the full definition; the export is checked before it is used.
    """
    for attempt in range(3):
        arcpy.management.ClearWorkspaceCache()
        arcpy.Describe(nd)
        if os.path.exists(base_xml):
            os.remove(base_xml)
        arcpy.na.CreateTemplateFromNetworkDataset(nd, base_xml)
        with open(base_xml, encoding="utf-8-sig") as f:
            if "<EvaluatedNetworkAttributes" in f.read():
                return base_xml
        _msg("Template export was incomplete, retrying (%d)" % (attempt + 1))
    raise arcpy.ExecuteError("ArcGIS Pro exported an incomplete network template for " + nd)


def create_network(roads, network_name=DEFAULT_NETWORK, template_out=None):
    """Create and build a network dataset with Driving, Walking and Cycling modes.

    Returns the network dataset path.
    """
    _check_na()
    try:
        fds = os.path.dirname(roads)
        source = os.path.basename(roads)
        nd = os.path.join(fds, network_name)
        if arcpy.Exists(nd):
            arcpy.management.Delete(nd)
        work = tempfile.mkdtemp(prefix="osm2network_")
        base_xml = os.path.join(work, "base_template.xml")
        out_xml = template_out or os.path.join(work, "osm_network.xml")

        _progress("Creating a plain network to read Pro's template format")
        arcpy.na.CreateNetworkDataset(fds, network_name, [source], "NO_ELEVATION")
        _export_template(nd, base_xml)
        arcpy.management.Delete(nd)

        _progress("Adding costs, restrictions and travel modes to the template")
        T.build_file(base_xml, out_xml, source)

        _progress("Creating the network dataset from the template")
        arcpy.na.CreateNetworkDatasetFromTemplate(out_xml, fds)
        _progress("Building the network dataset")
        t = time.time()
        arcpy.na.BuildNetwork(nd)
        _msg("Built %s in %.1f s" % (nd, time.time() - t))
        modes = list(arcpy.nax.GetTravelModes(nd).keys())
        _msg("Travel modes: " + ", ".join(modes))
        return nd
    finally:
        arcpy.CheckInExtension("Network")


# ---------------------------------------------------------------------------
# 5. Complete process
# ---------------------------------------------------------------------------

def complete(osm_file, gdb, fds_name=DEFAULT_FDS, network_name=DEFAULT_NETWORK,
             spatial_ref=None, overwrite=False, keep_connected=True):
    roads = import_osm(osm_file, gdb, fds_name, DEFAULT_ROADS, spatial_ref, overwrite, keep_connected)
    add_indexes(roads)
    return create_network(roads, network_name)


def update_network(nd, osm_file, keep_connected=True):
    """Reload a network dataset's roads from a newer OSM file and rebuild it.

    The network dataset, its attributes and travel modes, and the feature
    class names stay the same, so maps, layers and services that use the
    network keep working. Stop services that use the network first: the
    roads are replaced and the network is rebuilt in place.

    Returns the network dataset path.
    """
    _check_na()
    try:
        t0 = time.time()
        roads = _line_source(nd)
        fds = os.path.dirname(nd)
        sr = arcpy.Describe(fds).spatialReference
        before = int(arcpy.management.GetCount(roads)[0])
        missing = [f for f in E.FIELD_NAMES if not arcpy.ListFields(roads, f)]
        if missing:
            raise arcpy.ExecuteError("%s was not created by OSM2Network (missing fields: %s)"
                                     % (roads, ", ".join(missing)))

        _progress("Reading OSM ways and nodes")
        ways, ids, lons, lats = E.read_osm(osm_file, log=_msg)
        if not ways or not len(ids):
            raise arcpy.ExecuteError("No routable roads found in " + osm_file)
        tmp_fc = _write_edges_wgs84(ways, ids, lons, lats, keep_connected)
        tmp_proj = arcpy.CreateUniqueName("osm_roads_proj", arcpy.env.scratchGDB)
        _progress("Projecting to %s" % sr.name)
        arcpy.management.Project(tmp_fc, tmp_proj, sr)
        arcpy.management.Delete(tmp_fc)

        _progress("Replacing the roads in " + roads)
        # Sources of a network dataset can only be edited in an edit session.
        gdb = os.path.dirname(fds)
        editor = arcpy.da.Editor(gdb)
        editor.startEditing(False, False)
        editor.startOperation()
        try:
            with arcpy.da.UpdateCursor(roads, ["OID@"]) as cur:
                for _ in cur:
                    cur.deleteRow()
            editor.stopOperation()
            editor.stopEditing(True)
        except Exception:
            editor.abortOperation()
            editor.stopEditing(False)
            raise
        arcpy.management.Append(tmp_proj, roads, "NO_TEST")
        arcpy.management.Delete(tmp_proj)
        after = int(arcpy.management.GetCount(roads)[0])
        _msg("Edges: %d before, %d after" % (before, after))

        _progress("Building the network dataset")
        t = time.time()
        arcpy.na.BuildNetwork(nd)
        _msg("Built %s in %.1f s" % (nd, time.time() - t))
        modes = list(arcpy.nax.GetTravelModes(nd).keys())
        _msg("Travel modes: " + ", ".join(modes))
        _msg("Updated in %.1f s" % (time.time() - t0))
        return nd
    finally:
        arcpy.CheckInExtension("Network")


# ---------------------------------------------------------------------------
# 6. Check
# ---------------------------------------------------------------------------

def _line_source(nd):
    """Path of the line feature class that feeds a network dataset."""
    fds = os.path.dirname(nd)
    for src in arcpy.Describe(nd).sources:
        path = os.path.join(fds, src.name)
        if arcpy.Exists(path) and arcpy.Describe(path).shapeType == "Polyline":
            return path
    raise arcpy.ExecuteError("No line source found in " + nd)


def check_network(nd, pairs=50, seed=42, out_routes=None, modes=TRAVEL_MODES):
    """Solve random routes for each travel mode and report how many succeed.

    Returns a dict {mode: (solved, tried)}.
    """
    _check_na()
    try:
        roads = _line_source(nd)
        rnd = random.Random(seed)
        all_modes = arcpy.nax.GetTravelModes(nd)
        results = {}
        route_rows = []
        for mode in modes:
            field = _MODE_FIELD.get(mode)
            pts = []
            where = "%s = 1" % field if field else None
            with arcpy.da.SearchCursor(roads, ["SHAPE@"], where) as cur:
                for (shp,) in cur:
                    pts.append(shp.positionAlongLine(0.5, True).firstPoint)
            if len(pts) < 2:
                _msg("%s: not enough edges to test" % mode)
                continue
            route = arcpy.nax.Route(nd)
            route.travelMode = all_modes[mode]
            fields = ["RouteName", "Sequence", "SHAPE@XY"]
            with route.insertCursor(arcpy.nax.RouteInputDataType.Stops, fields) as cur:
                for k in range(pairs):
                    a, b = rnd.sample(pts, 2)
                    cur.insertRow(["%s_%d" % (mode, k), 1, (a.X, a.Y)])
                    cur.insertRow(["%s_%d" % (mode, k), 2, (b.X, b.Y)])
            t = time.time()
            res = route.solve()
            secs = time.time() - t
            solved = 0
            if res.solveSucceeded:
                # Route output names its totals by unit (Total_Minutes, Total_Kilometers).
                with res.searchCursor(arcpy.nax.RouteOutputDataType.Routes,
                                      ["Name", "Total_Minutes", "Total_Kilometers", "SHAPE@"]) as cur:
                    for name, minutes, km, shape in cur:
                        solved += 1
                        meters = km * 1000.0 if km is not None else None
                        route_rows.append((mode, name, minutes, meters, shape))
            results[mode] = (solved, pairs)
            _msg("%s: %d of %d routes solved (%.2f s)" % (mode, solved, pairs, secs))
        if out_routes and route_rows:
            folder, name = os.path.split(out_routes)
            if arcpy.Exists(out_routes):
                arcpy.management.Delete(out_routes)
            arcpy.management.CreateFeatureclass(folder, name, "POLYLINE",
                                                spatial_reference=arcpy.Describe(roads).spatialReference)
            arcpy.management.AddField(out_routes, "TravelMode", "TEXT", field_length=16)
            arcpy.management.AddField(out_routes, "RouteName", "TEXT", field_length=64)
            arcpy.management.AddField(out_routes, "Minutes", "DOUBLE")
            arcpy.management.AddField(out_routes, "Meters", "DOUBLE")
            with arcpy.da.InsertCursor(out_routes, ["TravelMode", "RouteName", "Minutes", "Meters", "SHAPE@"]) as cur:
                for r in route_rows:
                    cur.insertRow(r)
            _msg("Routes written to " + out_routes)
        return results
    finally:
        arcpy.CheckInExtension("Network")
