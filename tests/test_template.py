"""Template builder against a template exported by ArcGIS Pro 3.7.

tests/data/base_template_pro37.xml was written by
arcpy.na.CreateTemplateFromNetworkDataset for a plain network (Length only)
on the Monaco roads. To refresh it for a new Pro version, run Import OSM Roads,
then arcpy.na.CreateNetworkDataset(<feature dataset>, "Plain_ND", ["Roads"],
"NO_ELEVATION") and arcpy.na.CreateTemplateFromNetworkDataset on it.
"""
import json
import os
import xml.etree.ElementTree as ET

import pytest

from osm2network import template as T

BASE = os.path.join(os.path.dirname(__file__), "data", "base_template_pro37.xml")


@pytest.fixture(scope="module")
def built():
    with open(BASE, encoding="utf-8-sig") as f:
        base = f.read()
    return ET.fromstring(T.build(base, "Roads"))


def names(root, tag):
    return [e.findtext("Name") for e in root.iter(tag)]


def test_output_is_well_formed_and_keeps_length(built):
    attrs = names(built, "EvaluatedNetworkAttribute")
    assert attrs[0] == "Length"


def test_costs_and_restrictions(built):
    attrs = {e.findtext("Name"): e for e in built.iter("EvaluatedNetworkAttribute")}
    for cost in ("DriveTime", "WalkTime", "BikeTime"):
        assert attrs[cost].findtext("UsageType") == "esriNAUTCost"
        assert attrs[cost].findtext("Units") == "Minutes"
    for r in T.RESTR:
        assert attrs[r[0]].findtext("UsageType") == "esriNAUTRestriction"
    ids = [int(e.findtext("ID")) for e in attrs.values()]
    assert len(ids) == len(set(ids))


def test_every_attribute_has_source_assignments(built):
    assigned = {}
    for a in built.iter("NetworkAssignment"):
        if a.findtext("IsDefault") == "false":
            assert a.findtext("NetworkSourceName") == "Roads"
            assigned.setdefault(a.findtext("NetworkAttributeName"), set()).add(a.findtext("NetworkEdgeDirection"))
    both = {"esriNEDAlongDigitized", "esriNEDAgainstDigitized"}
    for name in ["Length", "DriveTime", "WalkTime", "BikeTime"] + [r[0] for r in T.RESTR]:
        assert assigned[name] == both, name


def test_travel_modes(built):
    props = {}
    for p in built.find("Properties").iter("PropertySetProperty"):
        props[p.findtext("Key")] = p.find("Value")
    assert props["TravelModeCount"].text == "3"
    assert props["DefaultTravelModeName"].text == "Driving"
    modes = [json.loads(props["TravelMode%d" % k].text) for k in range(3)]
    assert [m["name"] for m in modes] == ["Driving", "Walking", "Cycling"]
    attrs = set(names(built, "EvaluatedNetworkAttribute"))
    for m in modes:
        assert m["impedanceAttributeName"] in attrs
        assert set(m["restrictionAttributeNames"]) <= attrs


def test_unexpected_layout_is_reported():
    with pytest.raises(ValueError):
        T.build("<DENetworkDataset><Name>x</Name></DENetworkDataset>")


def build_xml(time_zone):
    with open(BASE, encoding="utf-8-sig") as f:
        return ET.fromstring(T.build(f.read(), "Roads", time_zone=time_zone))


def test_directions_are_configured(built):
    nd = built.find("NetworkDirections")
    assert nd is not None
    assert nd.findtext("LengthAttributeName") == "Length"
    assert nd.findtext("TimeAttributeName") == "DriveTime"
    assert nd.findtext("RoadClassAttributeName") == "RoadClass"
    fields = built.find("EdgeFeatureSources/EdgeFeatureSource/NetworkSourceDirections/StreetNameFields")
    assert [f.findtext("FullNameFieldName") for f in fields] == ["name", "ref"]
    assert [f.findtext("Priority") for f in fields] == ["1", "2"]


def test_road_class_and_hierarchy(built):
    attrs = {e.findtext("Name"): e for e in built.iter("EvaluatedNetworkAttribute")}
    assert attrs["RoadClass"].findtext("UsageType") == "esriNAUTDescriptor"
    assert attrs["Hierarchy"].findtext("UsageType") == "esriNAUTHierarchy"
    assert built.findtext("HierarchyAttributeName") == "Hierarchy"
    assert [int(v.text) for v in built.find("HierarchyMaxValues")] == list(T.HIERARCHY_MAX_VALUES)
    assert "TimeZoneID" not in attrs
    assert built.find("TimeZoneAttributeName") is None


def _run_prelogic(prelogic, func, value):
    scope = {}
    exec(prelogic, scope)
    return scope[func](value)


@pytest.mark.parametrize("highway,road_class,level", [
    ("motorway", 2, 1), ("trunk_link", 3, 1), ("primary", 6, 2), ("secondary_link", 3, 2),
    ("residential", 1, 3), ("footway", 1, 3), (None, 1, 3)])
def test_road_class_and_level_expressions(highway, road_class, level):
    assert _run_prelogic(T.ROAD_CLASS_PRELOGIC, "road_class", highway) == road_class
    assert _run_prelogic(T.HIERARCHY_PRELOGIC, "level", highway) == level


def test_time_zone_attribute():
    root = build_xml(True)
    attrs = {e.findtext("Name"): e for e in root.iter("EvaluatedNetworkAttribute")}
    assert attrs["TimeZoneID"].findtext("UsageType") == "esriNAUTDescriptor"
    assert root.findtext("TimeZoneAttributeName") == "TimeZoneID"
    assert root.findtext("TimeZoneTableName") == "TimeZones"
    values = [a.find(".//PropertySetProperty[Key='ConstantValue']/Value").text
              for a in root.iter("NetworkAssignment")
              if a.findtext("NetworkAttributeName") == "TimeZoneID" and a.findtext("IsDefault") == "false"]
    assert values == ["1", "1"]
    ids = [int(e.findtext("ID")) for e in attrs.values()]
    assert len(ids) == len(set(ids))


def test_barrier_and_turn_sources_get_restrictions():
    with open(BASE, encoding="utf-8-sig") as f:
        root = ET.fromstring(T.build(f.read(), "Roads", junction_source="Roads_Barriers", turn_source="Roads_Turns"))
    got = {}
    for a in root.iter("NetworkAssignment"):
        src = a.findtext("NetworkSourceName")
        if src in ("Roads_Barriers", "Roads_Turns"):
            assert a.findtext("NetworkEdgeDirection") == "esriNEDNone"
            expr = a.find(".//PropertySetProperty[Key='Expression']/Value").text
            got[(src, a.findtext("NetworkAttributeName"))] = expr
    assert got == {
        ("Roads_Barriers", "Driving: Not Allowed"): "!car_ok! != 1",
        ("Roads_Barriers", "Walking: Not Allowed"): "!foot_ok! != 1",
        ("Roads_Barriers", "Cycling: Not Allowed"): "!bike_ok! != 1",
        ("Roads_Turns", "Driving: Not Allowed"): "!car_r! == 1",
        ("Roads_Turns", "Cycling: Not Allowed"): "!bike_r! == 1",
    }
