import os
import sys

import pytest

from osm2network import edges as E
from osm2network import odbench as B

HERE = os.path.dirname(__file__)
AMS = os.path.join(HERE, "data", "amsterdam-centre-roads.osm.pbf")
AMS_OD = os.path.join(HERE, "..", "benchmarks", "od", "amsterdam-centre.csv")
IDX = {n: i for i, n in enumerate(E.FIELD_NAMES)}


def edge(a, b, xa, xb, minutes, km=1.0, oneway="B"):
    values = [None] * len(E.FIELD_NAMES)
    values[IDX["osm_id"]] = float(a * 100 + b)
    values[IDX["oneway"]] = oneway
    values[IDX["car_ok"]] = 1
    values[IDX["car_min"]] = minutes
    values[IDX["length_m"]] = km * 1000
    return E.Edge([xa, xb], tuple(values), (a, b))


@pytest.fixture
def square():
    # 1 -> 2 -> 3 is one-way and fast; 1 - 4 - 3 is two-way and slow
    return B.DriveGraph([
        edge(1, 2, (0, 0), (0.01, 0), 1.0, oneway="FT"),
        edge(2, 3, (0.01, 0), (0.01, 0.01), 1.0, oneway="FT"),
        edge(1, 4, (0, 0), (0, 0.01), 5.0, 2.0),
        edge(4, 3, (0, 0.01), (0.01, 0.01), 5.0, 2.0),
        edge(1, 4, (0, 0), (0, 0.01), 9.0, 3.0),     # slower parallel edge is ignored
    ])


def _routes(g):
    n = {round(float(x), 3): i for i, x in enumerate(g.lon + g.lat * 10)}
    one, three = n[0.0], n[0.11]
    return g.route_many([(one, three), (three, one), (one, one)])


def test_oneway_and_parallel_edges(square):
    (t1, k1), (t2, k2), (t3, k3) = _routes(square)
    assert (t1, k1) == (pytest.approx(2.0), pytest.approx(2.0))
    assert (t2, k2) == (pytest.approx(10.0), pytest.approx(4.0))   # back the slow way, not against the one-way
    assert (t3, k3) == (pytest.approx(0.0), pytest.approx(0.0))


def test_pure_python_fallback_matches(square, monkeypatch):
    monkeypatch.setitem(sys.modules, "scipy", None)
    monkeypatch.setitem(sys.modules, "scipy.sparse", None)
    square._csr = None
    assert [r[0] for r in _routes(square)] == [pytest.approx(2.0), pytest.approx(10.0), pytest.approx(0.0)]


def test_snap(square):
    i, d = square.snap(0.0101, 0.0)
    assert (square.lon[i], square.lat[i]) == (0.01, 0.0)
    assert d < 20


def test_gate_messages():
    ok = {"failed": 0, "in_range_pct": 100.0, "median_ratio": 1.0}
    assert B.gate(ok) == []
    assert len(B.gate({"failed": 2, "in_range_pct": 80.0, "median_ratio": 1.10})) == 3


def test_generate_check_and_rebaseline(tmp_path):
    ways, ids, lons, lats = E.read_osm(AMS, log=lambda *_: None)
    es = E.keep_largest_components(E.build_edges(ways, ids, lons, lats), log=lambda *_: None)
    g = B.DriveGraph(es)
    rows = B.generate(g, pairs=30, seed=7, bands=((0.3, 1), (1, 2), (2, 5)))
    assert len(rows) == 30
    out = tmp_path / "od.csv"
    B.write_csv(str(out), rows)
    back = B.read_csv(str(out))
    results, s = B.check(g, back)
    assert s["failed"] == 0 and s["in_range_pct"] == 100.0
    assert B.gate(s) == []
    # a slower network moves every trip outside its range and fails the gate
    for r in back:
        r["max_min"] = str(float(r["base_min"]) * 0.5)
    _, s2 = B.check(g, back)
    assert s2["too_slow"] == 30 and B.gate(s2)
    B.rebaseline(g, back)
    assert B.check(g, back)[1]["in_range_pct"] == 100.0


def test_committed_amsterdam_benchmark_passes():
    """CI gate: the edge rules must keep the committed Amsterdam trips in range.

    If a rule change moves travel times on purpose, run
    python tools/od_benchmark.py rebaseline --osm tests/data/amsterdam-centre-roads.osm.pbf \
        --od benchmarks/od/amsterdam-centre.csv
    and commit the CSV so the change is visible in review.
    """
    ways, ids, lons, lats = E.read_osm(AMS, log=lambda *_: None)
    g = B.DriveGraph(E.keep_largest_components(E.build_edges(ways, ids, lons, lats), log=lambda *_: None))
    _, s = B.check(g, B.read_csv(AMS_OD))
    assert B.gate(s) == [], B.summary_markdown("amsterdam-centre", s)
