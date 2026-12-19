from osm2network import rules


def test_maxspeed_parsing():
    assert rules.parse_maxspeed("50") == 50
    assert rules.parse_maxspeed("50 km/h") == 50
    assert round(rules.parse_maxspeed("30 mph"), 1) == 48.3
    assert rules.parse_maxspeed("signals") is None
    assert rules.parse_maxspeed(None) is None


def test_oneway():
    assert rules.oneway({"highway": "residential"}) == "B"
    assert rules.oneway({"oneway": "yes"}) == "FT"
    assert rules.oneway({"oneway": "-1"}) == "TF"
    assert rules.oneway({"junction": "roundabout"}) == "FT"
    assert rules.oneway({"highway": "motorway"}) == "FT"
    assert rules.oneway({"oneway": "yes", "oneway:bicycle": "no"}, for_bike=True) == "B"
    assert rules.oneway({"oneway": "yes", "cycleway": "opposite"}, for_bike=True) == "B"


def test_modes():
    assert rules.modes({"highway": "residential"}) == (True, True, 15.0)
    assert rules.modes({"highway": "motorway"}) == (True, False, None)
    assert rules.modes({"highway": "footway"}) == (False, True, 6.0)
    assert rules.modes({"highway": "cycleway"}) == (False, True, 15.0)
    assert rules.modes({"highway": "residential", "access": "private"}) == (False, False, None)
    assert rules.modes({"highway": "residential", "access": "no", "foot": "yes"}) == (False, True, None)
    assert rules.modes({"highway": "primary", "bicycle": "no"})[2] is None


def test_car_speed():
    assert rules.car_speed({"highway": "primary"}) == 65
    assert rules.car_speed({"highway": "primary", "maxspeed": "50"}) == 50
    assert rules.car_speed({"highway": "primary", "maxspeed": "120"}) == 65


def test_is_routable():
    assert rules.is_routable({"highway": "residential"})
    assert not rules.is_routable({"building": "yes"})
    assert not rules.is_routable({"highway": "pedestrian", "area": "yes"})
    assert not rules.is_routable({"highway": "proposed"})
