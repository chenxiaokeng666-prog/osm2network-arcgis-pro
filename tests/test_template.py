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
