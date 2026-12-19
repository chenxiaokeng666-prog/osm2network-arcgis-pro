"""OSM tag rules: which modes may use a way, travel direction and speed.

Speeds follow the defaults of the OSRM car, foot and bicycle profiles in a
simplified form. Edit the tables below to tune the network for your region;
every value is documented in docs/data-model.md.
"""

# km/h per highway class for cars
CAR_SPEED = {
    "motorway": 90, "motorway_link": 45, "trunk": 85, "trunk_link": 40,
    "primary": 65, "primary_link": 30, "secondary": 55, "secondary_link": 25,
    "tertiary": 40, "tertiary_link": 20, "unclassified": 25, "residential": 25,
    "living_street": 10, "service": 15,
}
WALK_SPEED = 5.0     # km/h
BIKE_SPEED = 15.0    # km/h
BIKE_PUSH = 6.0      # km/h, pushing the bike on footways

FOOT_HIGHWAYS = (set(CAR_SPEED) - {"motorway", "motorway_link"}) | {
    "footway", "pedestrian", "path", "steps", "track", "cycleway", "bridleway",
    "corridor", "platform"}
BIKE_HIGHWAYS = (set(CAR_SPEED) - {"motorway", "motorway_link"}) | {
    "cycleway", "path", "track"}
BIKE_PUSH_HIGHWAYS = {"footway", "pedestrian", "platform", "corridor"}

NO = {"no", "private", "agricultural", "forestry", "delivery"}
YES = {"yes", "designated", "permissive", "official"}

# tags copied from OSM; everything else is dropped
TAGS = ("highway", "name", "ref", "oneway", "oneway:bicycle", "cycleway", "junction",
        "maxspeed", "access", "motor_vehicle", "motorcar", "vehicle", "foot",
        "bicycle", "service", "area")


def is_routable(tags):
    """True for ways that at least one travel mode can use."""
    if "highway" not in tags or tags.get("area") == "yes":
        return False
    car, foot, bike = modes(tags)
    return bool(car or foot or bike)


def parse_maxspeed(value):
    """'50', '30 mph', '50 km/h' -> km/h, or None."""
    if not value:
        return None
    v = value.strip().lower()
    try:
        if v.endswith("mph"):
            return float(v[:-3]) * 1.609344
        return float(v.split()[0])
    except ValueError:
        return None


def oneway(tags, for_bike=False):
    """Allowed direction relative to the OSM way: 'FT', 'TF' or 'B' (both)."""
    if for_bike:
        if tags.get("oneway:bicycle") in ("no", "0", "false"):
            return "B"
        if tags.get("cycleway") in ("opposite", "opposite_lane", "opposite_track"):
            return "B"
    v = tags.get("oneway")
    if v in ("yes", "1", "true"):
        return "FT"
    if v in ("-1", "reverse"):
        return "TF"
    if v in ("no", "0", "false"):
        return "B"
    if tags.get("junction") in ("roundabout", "circular"):
        return "FT"
    if tags.get("highway") == "motorway" and not for_bike:
        return "FT"
    return "B"


def modes(tags):
    """Return (car_allowed, foot_allowed, bike_speed_kmh_or_None)."""
    hw = tags.get("highway")
    access = tags.get("access")
    car = hw in CAR_SPEED and tags.get("area") != "yes"
    mv = tags.get("motorcar") or tags.get("motor_vehicle") or tags.get("vehicle")
    if car and ((access in NO and mv not in YES) or mv in NO):
        car = False
    if hw == "service" and tags.get("service") == "emergency_access":
        car = False
    foot = hw in FOOT_HIGHWAYS
    if tags.get("foot") in YES:
        foot = True
    if tags.get("foot") in NO or (access in NO and tags.get("foot") not in YES):
        foot = False
    bike = None
    if hw in BIKE_HIGHWAYS or tags.get("bicycle") in YES:
        bike = BIKE_SPEED
    elif hw in BIKE_PUSH_HIGHWAYS:
        bike = BIKE_PUSH
    if tags.get("bicycle") in NO or (access in NO and tags.get("bicycle") not in YES):
        bike = None
    return car, foot, bike


def car_speed(tags):
    """Car speed in km/h: the class default, capped by maxspeed when tagged."""
    base = CAR_SPEED.get(tags.get("highway"), 0)
    ms = parse_maxspeed(tags.get("maxspeed"))
    if ms:
        return min(base, ms) if base else ms
    return base
