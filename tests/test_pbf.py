"""The PBF reader must agree with the XML reader and, when installed, with osmium."""
import os

import pytest

from osm2network import edges as E
from osm2network import osmxml, pbf, rules

HERE = os.path.dirname(__file__)
MONACO = os.environ.get("OSM2NETWORK_TEST_PBF", os.path.join(HERE, "data", "monaco.osm.pbf"))

needs_monaco = pytest.mark.skipif(not os.path.exists(MONACO), reason="monaco.osm.pbf not downloaded")


def test_zigzag():
    assert [pbf._zz(x) for x in (0, 1, 2, 3, 4)] == [0, -1, 1, -2, 2]


def test_varint():
    assert pbf._varint(b"\x96\x01", 0) == (150, 2)
    assert pbf._packed_uint(b"\x03\x8e\x02\x9e\xa7\x05") == [3, 270, 86942]
    assert pbf._packed_sint_delta(bytes([2, 2, 1])) == [1, 2, 1]


def test_xml_reader():
    ways = list(osmxml.read_ways(os.path.join(HERE, "data", "tiny.osm"), rules.is_routable))
    assert len(ways) == 5
    nodes = {i: (x, y) for ids, xs, ys in osmxml.read_nodes(os.path.join(HERE, "data", "tiny.osm"))
             for i, x, y in zip(ids, xs, ys)}
    assert nodes[1] == (7.42, 43.73)


@needs_monaco
def test_monaco_against_osmium():
    osmium = pytest.importorskip("osmium")
    ours = {wid: (tags, refs) for wid, tags, refs in pbf.read_ways(MONACO, lambda t: "highway" in t)}
    theirs = {}

    class H(osmium.SimpleHandler):
        def way(self, w):
            if "highway" in w.tags:
                theirs[w.id] = (dict(w.tags), [n.ref for n in w.nodes])

    H().apply_file(MONACO)
    assert ours == theirs

    need = {r for _, refs in ours.values() for r in refs}
    mine = {i: (x, y) for ids, xs, ys in pbf.read_nodes(MONACO, need) for i, x, y in zip(ids, xs, ys)}
    ref = {}

    class N(osmium.SimpleHandler):
        def node(self, n):
            if n.id in need:
                ref[n.id] = (n.location.lon, n.location.lat)

    N().apply_file(MONACO)
    assert mine.keys() == ref.keys()
    for k, (x, y) in ref.items():
        assert mine[k] == pytest.approx((x, y), abs=1e-7)


@needs_monaco
def test_monaco_edges():
    ways, ids, lons, lats = E.read_osm(MONACO, log=lambda *_: None)
    es = list(E.build_edges(ways, ids, lons, lats))
    assert len(ways) > 2000
    assert len(es) > 4000
    assert sum(e.values[E.FIELD_NAMES.index("car_ok")] for e in es) > 2000
