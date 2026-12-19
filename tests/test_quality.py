import os

import pytest

from osm2network import quality as Q

HERE = os.path.dirname(__file__)
QOSM = os.path.join(HERE, "data", "quality.osm")
AMS = os.path.join(HERE, "data", "amsterdam-centre-roads.osm.pbf")


@pytest.fixture(scope="module")
def report():
    es, tags = Q.build(QOSM, log=lambda *_: None)
    return Q.analyze(es, tags)


def test_arabic_detection():
    assert Q.is_arabic("طريق الملك فهد")
    assert not Q.is_arabic("King Fahd Road")
    assert not Q.is_arabic(None)


def test_coverage_by_class(report):
    summary, _ = report
    by = {r["highway"]: r for r in summary["by_class"]}
    # primary: 201 and 202 (2 km) named in Arabic, 203 (1 km) not named; only 201 has name:en
    assert by["primary"]["ways"] == 3
    assert by["primary"]["name_ar_pct"] == pytest.approx(67, abs=2)
    assert by["primary"]["maxspeed_pct"] == pytest.approx(67, abs=2)
    assert by["primary"]["name_en_pct"] == pytest.approx(32, abs=2)
    assert by["secondary"]["name_en_pct"] == 100.0
    assert summary["coverage_pct"]["lanes"] > 0


def test_major_road_issues(report):
    _, issues = report
    kinds = {(i["issue"], i["osm_id"]) for i in issues}
    assert ("major_unnamed", 203) in kinds
    assert ("major_no_maxspeed", 203) in kinds
    assert ("major_no_maxspeed", 204) in kinds
    assert ("major_no_maxspeed", 201) not in kinds


def test_island_and_near_miss(report):
    summary, issues = report
    assert summary["connectivity"]["car"]["components"] == 2
    assert {i["osm_id"] for i in issues if i["issue"] == "car_island_or_trap"} == {207}
    near = {i["osm_id"] for i in issues if i["issue"] == "near_miss"}
    assert near == {205, 206}
    assert summary["dead_ends"] == 4
    assert summary["near_misses"] == 2


def test_markdown_and_real_data():
    es, tags = Q.build(AMS, log=lambda *_: None)
    summary, issues = Q.analyze(es, tags)
    assert summary["car_km"] > 250
    assert summary["coverage_pct"]["maxspeed"] > 90
    assert summary["connectivity"]["car"]["main_pct"] > 80
    md = Q.to_markdown(summary)
    assert "| residential |" in md and "Near misses" in md
