import csv

import pytest

from osm2network import template
from osm2network import traffic as T

TEMPLATE = "examples/traffic_profile_template.csv"


def _write(path, rows, header=("day", "hour", "speed_factor")):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return str(path)


def _full(value="1.0"):
    return [[d, h, value] for d in T.DAYS for h in range(24)]


def test_template_is_free_flow():
    days = T.read_csv(TEMPLATE)
    assert list(days) == list(T.DAYS)
    assert all(v == 1.0 for d in days.values() for v in d)


def test_test_fixture():
    days = T.read_csv("tests/data/traffic_test.csv")
    assert days["Sunday"][17] == 0.5 and days["Sunday"][3] == 1.0


def test_congestion_column(tmp_path):
    rows = [[i + 1, h, "40" if h == 8 else "0"] for i, _ in enumerate(T.DAYS) for h in range(24)]
    days = T.read_csv(_write(tmp_path / "c.csv", rows, ("day", "hour", "congestion_pct")))
    assert days["Monday"][8] == pytest.approx(1 / 1.4)      # 40% extra travel time
    assert days["Monday"][9] == 1.0


@pytest.mark.parametrize("bad, message", [
    (lambda r: r[:-1], "missing"),
    (lambda r: r + [r[0]], "twice"),
    (lambda r: [["Funday", 0, "1"]] + r[1:], "unknown day"),
    (lambda r: [["Sunday", 24, "1"]] + r[1:], "hour"),
    (lambda r: [["Sunday", 0, "1.5"]] + r[1:], "speed_factor"),
    (lambda r: [["Sunday", 0, "0"]] + r[1:], "speed_factor"),
])
def test_invalid(tmp_path, bad, message):
    with pytest.raises(T.ProfileError, match=message):
        T.read_csv(_write(tmp_path / "x.csv", bad(_full())))


def test_missing_columns(tmp_path):
    with pytest.raises(T.ProfileError, match="columns"):
        T.read_csv(_write(tmp_path / "x.csv", [["Sunday", 0]], ("day", "hour")))


def test_profiles_and_ids():
    rows = T.profiles(T.read_csv(TEMPLATE), "City")
    assert [r[0] for r in rows] == list(T.week_ids()) == [1, 2, 3, 4, 5, 6, 7]
    assert rows[0][1] == "City Sunday" and len(rows[0][2]) == T.N_SLICES == 24


def test_slices_match_template():
    assert T.SLICE_MINUTES == template.TRAFFIC_SLICE_MINUTES
    assert len(template.traffic_slice_fields()) == T.N_SLICES


def test_typical_minutes():
    assert T.typical_minutes(10.0, 0.5) == 20.0
