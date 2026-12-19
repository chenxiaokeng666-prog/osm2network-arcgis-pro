# -*- coding: utf-8 -*-
"""OSM2Network: OpenStreetMap to Network Dataset for ArcGIS Pro.

Python toolbox. Add it to a Pro project from the Catalog pane
(Toolboxes > Add Toolbox) and run the tools from the Geoprocessing pane.
"""
import importlib
import os
import sys

import arcpy

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import osm2network  # noqa: E402
from osm2network import arcgis_ops, edges, rules, template  # noqa: E402

# Pick up code edits without restarting Pro (Refresh the toolbox in Catalog).
for _m in (rules, edges, template, arcgis_ops):
    importlib.reload(_m)


def _param(name, label, datatype, direction="Input", required=True, category=None, derived=False):
    ptype = "Derived" if derived else ("Required" if required else "Optional")
    return arcpy.Parameter(name=name, displayName=label, datatype=datatype,
                           parameterType=ptype, direction=direction, category=category)


def _osm_file_param(label="Input OSM File"):
    p = _param("in_osm_file", label, "DEFile")
    p.filter.list = ["pbf", "osm"]
    return p


def _keep_connected_param():
    p = _param("keep_connected", "Keep Only the Largest Connected Network", "GPBoolean", required=False)
    p.value = True
    return p


class Toolbox(object):
    def __init__(self):
        self.label = "OSM2Network"
        self.alias = "osm2network"
        self.description = ("Build ArcGIS Pro network datasets with Driving, Walking and "
                            "Cycling travel modes from OpenStreetMap data. Version %s."
                            % osm2network.__version__)
        self.tools = [CreateOSMNetworkDataset, UpdateOSMNetworkDataset, CheckOSMNetwork,
                      DownloadOSMExtract, ImportOSMRoads, AddOSMAttributeIndexes,
                      BuildOSMNetworkDataset]


class DownloadOSMExtract(object):
    def __init__(self):
        self.label = "1. Download OSM Extract"
        self.description = ("Downloads an OpenStreetMap extract (.osm.pbf) from a URL, "
                            "for example a country or region file from Geofabrik.")
        self.category = "Step by step"
        self.canRunInBackground = True

    def getParameterInfo(self):
        url = _param("url", "Extract URL", "GPString")
        url.value = "https://download.geofabrik.de/europe/monaco-latest.osm.pbf"
        out = _param("out_file", "Output OSM File", "DEFile", direction="Output")
        out.filter.list = ["pbf", "osm"]
        return [url, out]

    def execute(self, parameters, messages):
        arcgis_ops.download_extract(parameters[0].valueAsText, parameters[1].valueAsText)


class ImportOSMRoads(object):
    def __init__(self):
        self.label = "2. Import OSM Roads"
        self.description = ("Reads an OpenStreetMap file (.osm.pbf or .osm), keeps the ways that "
                            "cars, pedestrians or bicycles can use, splits them at every "
                            "intersection, and writes a road feature class with access, "
                            "direction and travel-time fields. No extra software is needed.")
        self.category = "Step by step"
        self.canRunInBackground = True

    def getParameterInfo(self):
        osm = _osm_file_param()
        gdb = _param("out_gdb", "Output File Geodatabase", "DEWorkspace")
        gdb.filter.list = ["Local Database"]
        fds = _param("feature_dataset", "Feature Dataset Name", "GPString")
        fds.value = arcgis_ops.DEFAULT_FDS
        sr = _param("spatial_reference", "Coordinate System", "GPSpatialReference", required=False)
        ow = _param("overwrite", "Overwrite Existing Feature Dataset", "GPBoolean", required=False)
        ow.value = False
        kc = _keep_connected_param()
        out = _param("out_roads", "Output Roads", "DEFeatureClass", direction="Output", derived=True)
        return [osm, gdb, fds, sr, ow, kc, out]

    def execute(self, parameters, messages):
        p = parameters
        p[6].value = arcgis_ops.import_osm(p[0].valueAsText, p[1].valueAsText, p[2].valueAsText,
                                           arcgis_ops.DEFAULT_ROADS, p[3].value, bool(p[4].value),
                                           bool(p[5].value))


class AddOSMAttributeIndexes(object):
    def __init__(self):
        self.label = "3. Add OSM Attribute Indexes"
        self.description = ("Adds attribute indexes to the fields that the network reads "
                            "(highway, direction and access), which speeds up the build.")
        self.category = "Step by step"
        self.canRunInBackground = True

    def getParameterInfo(self):
        roads = _param("in_roads", "Input Roads", "DEFeatureClass")
        roads.filter.list = ["Polyline"]
        out = _param("out_roads", "Updated Roads", "DEFeatureClass", direction="Output", derived=True)
        return [roads, out]

    def execute(self, parameters, messages):
        parameters[1].value = arcgis_ops.add_indexes(parameters[0].valueAsText)


class BuildOSMNetworkDataset(object):
    def __init__(self):
        self.label = "4. Build OSM Network Dataset"
        self.description = ("Creates and builds a network dataset on the imported roads with "
                            "DriveTime, WalkTime and BikeTime costs, one-way and access "
                            "restrictions, and the Driving, Walking and Cycling travel modes. "
                            "Requires the Network Analyst extension.")
        self.category = "Step by step"
        self.canRunInBackground = True

    def getParameterInfo(self):
        roads = _param("in_roads", "Input Roads", "DEFeatureClass")
        roads.filter.list = ["Polyline"]
        name = _param("network_name", "Network Dataset Name", "GPString")
        name.value = arcgis_ops.DEFAULT_NETWORK
        tmpl = _param("out_template", "Save Template As (optional)", "DEFile",
                      direction="Output", required=False)
        tmpl.filter.list = ["xml"]
        out = _param("out_network", "Output Network Dataset", "DENetworkDataset", direction="Output", derived=True)
        return [roads, name, tmpl, out]

    def isLicensed(self):
        return arcpy.CheckExtension("Network") == "Available"

    def execute(self, parameters, messages):
        parameters[3].value = arcgis_ops.create_network(
            parameters[0].valueAsText, parameters[1].valueAsText, parameters[2].valueAsText)


class CreateOSMNetworkDataset(object):
    def __init__(self):
        self.label = "Create OSM Network Dataset"
        self.description = ("Creates a ready-to-use network dataset with Driving, Walking and "
                            "Cycling travel modes from an OpenStreetMap file. Runs Import OSM "
                            "Roads, Add OSM Attribute Indexes and Build OSM Network Dataset "
                            "in one go.")
        self.canRunInBackground = True

    def getParameterInfo(self):
        osm = _osm_file_param()
        gdb = _param("out_gdb", "Output File Geodatabase", "DEWorkspace")
        gdb.filter.list = ["Local Database"]
        fds = _param("feature_dataset", "Feature Dataset Name", "GPString")
        fds.value = arcgis_ops.DEFAULT_FDS
        name = _param("network_name", "Network Dataset Name", "GPString")
        name.value = arcgis_ops.DEFAULT_NETWORK
        sr = _param("spatial_reference", "Coordinate System", "GPSpatialReference", required=False)
        ow = _param("overwrite", "Overwrite Existing Feature Dataset", "GPBoolean", required=False)
        ow.value = False
        kc = _keep_connected_param()
        out = _param("out_network", "Output Network Dataset", "DENetworkDataset", direction="Output", derived=True)
        return [osm, gdb, fds, name, sr, ow, kc, out]

    def isLicensed(self):
        return arcpy.CheckExtension("Network") == "Available"

    def execute(self, parameters, messages):
        p = parameters
        p[7].value = arcgis_ops.complete(p[0].valueAsText, p[1].valueAsText, p[2].valueAsText,
                                         p[3].valueAsText, p[4].value, bool(p[5].value), bool(p[6].value))


class UpdateOSMNetworkDataset(object):
    def __init__(self):
        self.label = "Update OSM Network Dataset"
        self.description = ("Reloads the roads of a network dataset made by this toolbox from a "
                            "newer OpenStreetMap file and rebuilds it. The network dataset, its "
                            "travel modes and names stay the same, so maps and services that use "
                            "it keep working. Stop services that use the network before you run it.")
        self.canRunInBackground = True

    def getParameterInfo(self):
        nd = _param("in_network", "Network Dataset to Update", "DENetworkDataset")
        osm = _osm_file_param("New OSM File")
        kc = _keep_connected_param()
        out = _param("out_network", "Updated Network Dataset", "DENetworkDataset", direction="Output", derived=True)
        return [nd, osm, kc, out]

    def isLicensed(self):
        return arcpy.CheckExtension("Network") == "Available"

    def execute(self, parameters, messages):
        p = parameters
        p[3].value = arcgis_ops.update_network(p[0].valueAsText, p[1].valueAsText, bool(p[2].value))


class CheckOSMNetwork(object):
    def __init__(self):
        self.label = "Check OSM Network"
        self.description = ("Solves random routes with each travel mode and reports how many "
                            "succeed. Optionally saves the routes so you can see them on a map.")
        self.canRunInBackground = True

    def getParameterInfo(self):
        nd = _param("in_network", "Input Network Dataset", "DENetworkDataset")
        n = _param("pairs", "Routes per Travel Mode", "GPLong")
        n.value = 50
        n.filter.type = "Range"
        n.filter.list = [1, 10000]
        seed = _param("seed", "Random Seed", "GPLong", required=False)
        seed.value = 42
        out = _param("out_routes", "Output Routes (optional)", "DEFeatureClass",
                     direction="Output", required=False)
        return [nd, n, seed, out]

    def isLicensed(self):
        return arcpy.CheckExtension("Network") == "Available"

    def execute(self, parameters, messages):
        p = parameters
        arcgis_ops.check_network(p[0].valueAsText, int(p[1].value),
                                 int(p[2].value) if p[2].value is not None else 42,
                                 p[3].valueAsText)
