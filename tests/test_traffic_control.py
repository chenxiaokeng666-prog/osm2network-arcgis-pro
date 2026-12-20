"""Traffic control nodes (signals, stop, give way, crossings), gates, and names."""
import os

import pytest

from osm2network import edges as E
from osm2network import rules

HERE = os.path.dirname(__file__)
SIGNALS = os.path.join(HERE, "data", "signals.osm")
F = [f[0] for f in E.BARRIER_FIELDS]


def read(profile):
    ways, ids, lons, lats = E.read_osm(SIGNALS, log=lambda *_: None)
    barriers, _ = E.read_extras(SIGNALS, ways, log=lambda *_: None, profile=profile, nodes=(ids, lons, lats))
    return {b.node: dict(zip(F, b.values)) for b in barriers}


@pytest.mark.parametrize("tags,kind", [
    ({"highway": "traffic_signals"}, "traffic_signals"),
    ({"highway": "stop"}, "stop"),
    ({"highway": "give_way"}, "give_way"),
    ({"highway": "crossing", "crossing": "zebra"}, "crossing"),
    ({"highway": "crossing", "crossing": "traffic_signals"}, "crossing_signals"),
    ({"highway": "crossing", "crossing": "no"}, None),
    ({"barrier": "gate"}, None),
])
def test_control(tags, kind):
    assert rules.control(tags) == kind


def test_node_delays():
    sa = "Saudi Arabia"
    assert rules.node_delays({"highway": "traffic_signals"}, sa) == 20
    assert rules.node_delays({"highway": "traffic_signals"}) == 2
    assert rules.node_delays({"barrier": "gate"}) == 60
    assert rules.node_delays({"barrier": "bollard"}) == 0


def test_generic_profile_does_not_infer_signals():
    nodes = read("Generic")
    assert sorted(nodes) == [20, 21, 30, 31]
    assert nodes[30]["control"] == "crossing" and nodes[30]["delay_s"] == 0
    assert nodes[31]["control"] == "stop" and nodes[31]["delay_s"] == 2
    assert all(n["car_ok"] == n["foot_ok"] == n["bike_ok"] == 1 for n in nodes.values())


def test_signal_inference_is_off_by_default():
    assert not any(v["infer_signals"] for v in rules.NODE_DELAYS.values())
    assert 10 not in read("Saudi Arabia")


def test_inferred_signals_where_major_roads_cross(monkeypatch):
    monkeypatch.setitem(rules.NODE_DELAYS["Saudi Arabia"], "infer_signals", True)
    nodes = read("Saudi Arabia")
    # node 10: primary "A Road" crosses secondary "B Road" with no signal tagged
    assert nodes[10]["control"] == "inferred_signals" and nodes[10]["delay_s"] == 20
    # node 20 already has a tagged signal: nothing inferred there
    assert nodes[20]["control"] == "traffic_signals"
    assert sorted(n for n, v in nodes.items() if v["control"] == "inferred_signals") == [10]


def test_signal_nodes_of_one_junction_share_the_delay():
    nodes = read("Saudi Arabia")
    # nodes 20 and 21 are 20 m apart: a route passes both, so each gets half
    assert nodes[20]["delay_s"] == nodes[21]["delay_s"] == 10


def test_no_inferred_signal_at_a_road_that_just_continues():
    ways = [(1, {"highway": "primary", "name": "A"}, [1, 2]), (2, {"highway": "primary", "name": "A"}, [2, 3]),
            (3, {"highway": "residential"}, [2, 4])]
    nodes = ([1, 2, 3, 4], [0.0, 0.001, 0.002, 0.001], [0.0, 0.0, 0.0, 0.001])
    assert E.infer_signals(ways, nodes, [], "Saudi Arabia") == []


def test_no_inferred_signal_on_a_roundabout():
    ways = [(1, {"highway": "primary", "name": "A", "junction": "roundabout"}, [1, 2, 3]),
            (2, {"highway": "secondary", "name": "B"}, [4, 2, 5])]
    nodes = ([1, 2, 3, 4, 5], [0.0, 0.001, 0.002, 0.001, 0.001], [0.0, 0.0, 0.0, -0.001, 0.001])
    assert E.infer_signals(ways, nodes, [], "Saudi Arabia") == []


def test_names_arabic_first():
    assert rules.names({"name": "طريق الملك فهد", "name:en": "King Fahd Road"}) == ("طريق الملك فهد", "King Fahd Road")
    assert rules.names({"name": "Prince Turki Street"}) == ("Prince Turki Street", "Prince Turki Street")
    assert rules.names({"name": "شارع", "name:ar": "شارع"}) == ("شارع", "شارع")
    assert rules.names({}) == (None, None)


def test_unpaved_toll_roundabout():
    assert rules.unpaved({"surface": "sand"}) and rules.unpaved({"tracktype": "grade3"})
    assert not rules.unpaved({"surface": "asphalt"}) and not rules.unpaved({"tracktype": "grade1"})
    assert rules.car_speed({"highway": "primary", "surface": "sand"}) == 20
    assert rules.car_speed({"highway": "primary", "tracktype": "grade3"}) == 30
    assert rules.car_speed({"highway": "primary", "surface": "gravel"}) == 40
    assert rules.is_toll({"toll": "yes"}) and not rules.is_toll({})
    assert rules.is_roundabout({"junction": "roundabout"})


def test_edge_fields():
    ways, ids, lons, lats = E.read_osm(SIGNALS, log=lambda *_: None)
    es = list(E.build_edges(ways, ids, lons, lats))
    idx = {n: k for k, n in enumerate(E.FIELD_NAMES)}
    res = [e for e in es if e.values[idx["highway"]] == "residential"][0]
    a = [e for e in es if e.values[idx["name"]] == "A Road"][0]
    assert (a.values[idx["name_ar"]], a.values[idx["name_en"]]) == ("A Road", "A Road")
    assert (a.values[idx["lang_ar"]], a.values[idx["lang_en"]]) == ("ar", "en")
    assert res.values[idx["lang_ar"]] is None
