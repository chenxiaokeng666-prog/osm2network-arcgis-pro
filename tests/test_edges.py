import os

import pytest

from osm2network import edges as E

HERE = os.path.dirname(__file__)
TINY = os.path.join(HERE, "data", "tiny.osm")
IDX = {n: i for i, n in enumerate(E.FIELD_NAMES)}


@pytest.fixture(scope="module")
def tiny():
    ways, ids, lons, lats = E.read_osm(TINY, log=lambda *_: None)
    return ways, list(E.build_edges(ways, ids, lons, lats))


def v(edge, name):
    return edge.values[IDX[name]]


def test_reads_only_routable_ways(tiny):
    ways, _ = tiny
    # 105 is a building; 104 is private: kept, and avoided by every mode
    assert sorted(w[0] for w in ways) == [100, 101, 102, 103, 104, 106]


def test_private_is_avoided_not_closed(tiny):
    _, es = tiny
    prv = [e for e in es if v(e, "osm_id") == 104]
    assert prv and all(v(e, "car_ok") == 1 and v(e, "car_prv") == 1 for e in prv)
    assert all(v(e, "car_prv") == 0 for e in es if v(e, "osm_id") != 104)


def test_split_at_shared_nodes(tiny):
    _, es = tiny
    main = [e for e in es if v(e, "osm_id") == 100]
    # node 2 is shared with way 101, so way 100 becomes two edges
    assert len(main) == 2
    assert all(len(e.coords) == 2 for e in main)


def test_missing_node_drops_piece(tiny):
    _, es = tiny
    assert not [e for e in es if v(e, "osm_id") == 106]


def test_fields(tiny):
    _, es = tiny
    one = [e for e in es if v(e, "osm_id") == 101][0]
    assert v(one, "oneway") == "FT"
    assert v(one, "car_kph") == 24  # maxspeed=30 x 0.8
    assert v(one, "car_ok") == 1
    foot = [e for e in es if v(e, "osm_id") == 102][0]
    assert (v(foot, "car_ok"), v(foot, "foot_ok"), v(foot, "bike_ok")) == (0, 1, 1)
    assert v(foot, "car_min") is None
    mw = [e for e in es if v(e, "osm_id") == 103][0]
    assert (v(mw, "car_ok"), v(mw, "foot_ok"), v(mw, "bike_ok")) == (1, 0, 0)


def test_times_match_length(tiny):
    _, es = tiny
    for e in es:
        length = v(e, "length_m")
        assert length > 0
        if v(e, "walk_min") is not None:
            assert v(e, "walk_min") == pytest.approx(length / 1000 / 5.0 * 60, rel=1e-4)
        if v(e, "car_min") is not None:
            assert v(e, "car_min") == pytest.approx(length / 1000 / v(e, "car_kph") * 60, rel=1e-4)


def test_haversine():
    # one degree of latitude is about 111.2 km
    assert E.haversine(0, 0, 0, 1) == pytest.approx(111195, rel=1e-3)


def test_utm():
    assert E.utm_epsg(7.42, 43.73) == 32632
    assert E.utm_epsg(46.7, 24.7) == 32638
    assert E.utm_epsg(-70, -33) == 32719
