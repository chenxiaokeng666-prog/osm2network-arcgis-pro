from osm2network import edges as E

IDX = {n: i for i, n in enumerate(E.FIELD_NAMES)}


def edge(a, b, car=1, foot=1, bike=1, oneway="B", bike_oneway="B"):
    values = [None] * len(E.FIELD_NAMES)
    values[IDX["oneway"]] = oneway
    values[IDX["bike_oneway"]] = bike_oneway
    values[IDX["car_ok"]], values[IDX["foot_ok"]], values[IDX["bike_ok"]] = car, foot, bike
    values[IDX["car_min"]] = 1.0 if car else None
    values[IDX["walk_min"]] = 1.0 if foot else None
    values[IDX["bike_min"]] = 1.0 if bike else None
    return E.Edge([(0, 0), (1, 1)], tuple(values), (a, b))


def ok(e, field):
    return e.values[IDX[field]]


def test_island_is_closed_for_all_modes():
    main = [edge(1, 2), edge(2, 3), edge(3, 1)]
    island = [edge(10, 11)]
    out = E.keep_largest_components(main + island, log=lambda *_: None)
    assert [ok(e, "car_ok") for e in out] == [1, 1, 1, 0]
    assert [ok(e, "foot_ok") for e in out] == [1, 1, 1, 0]
    assert ok(out[3], "car_min") is None


def test_one_way_trap_is_closed_for_cars_only():
    # 3 -> 4 is one way and nothing leads back: a car could enter but never leave
    es = [edge(1, 2), edge(2, 3), edge(3, 1), edge(3, 4, oneway="FT", bike_oneway="B")]
    out = E.keep_largest_components(es, log=lambda *_: None)
    assert ok(out[3], "car_ok") == 0
    assert ok(out[3], "bike_ok") == 1     # bicycles may ride it both ways
    assert ok(out[3], "foot_ok") == 1


def test_reverse_one_way_loop_is_kept():
    es = [edge(1, 2, oneway="FT"), edge(2, 3, oneway="FT"), edge(1, 3, oneway="TF")]
    out = E.keep_largest_components(es, log=lambda *_: None)
    assert all(ok(e, "car_ok") == 1 for e in out)


def test_long_chain_does_not_recurse():
    n = 50000
    es = [edge(k, k + 1) for k in range(n)]
    out = E.keep_largest_components(es, log=lambda *_: None)
    assert sum(ok(e, "car_ok") for e in out) == n
