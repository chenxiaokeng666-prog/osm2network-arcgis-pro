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


# Barriers (OSM nodes tagged barrier=*). Values that stop each mode unless the
# node's access tags allow it; anything not listed lets every mode through.
BARRIER_BLOCKS_CAR = {
    "block", "bollard", "bus_trap", "chain", "cycle_barrier", "debris", "fence", "full-height_turnstile",
    "jersey_barrier", "kerb", "kissing_gate", "log", "motorcycle_barrier", "planter", "rope", "spikes", "stile",
    "sump_buster", "turnstile", "wall", "yes",
}
# a kerb that is lowered or flush and a rising bollard let vehicles through
OPEN_KERBS = {"lowered", "flush", "no"}
BARRIER_BLOCKS_FOOT = {"fence", "wall", "debris", "yes"}
BARRIER_BLOCKS_BIKE = {"fence", "wall", "stile", "full-height_turnstile", "turnstile", "kissing_gate", "debris", "yes"}
# gates are open unless the node says otherwise (access=private, locked=yes, ...)
BARRIER_TAGS = ("barrier", "kerb", "bollard", "access", "motor_vehicle", "motorcar", "vehicle", "foot", "bicycle", "locked")


def is_barrier(tags):
    return "barrier" in tags


def barrier_modes(tags):
    """(car_ok, foot_ok, bike_ok) at a barrier node."""
    b = tags.get("barrier")
    access = tags.get("access")
    locked = tags.get("locked") == "yes"
    car = b not in BARRIER_BLOCKS_CAR
    foot = b not in BARRIER_BLOCKS_FOOT
    bike = b not in BARRIER_BLOCKS_BIKE
    if (b == "kerb" and tags.get("kerb") in OPEN_KERBS) or (b == "bollard" and tags.get("bollard") == "rising"):
        car = bike = True
    if access in NO or locked:
        car = foot = bike = False
    elif access in YES:
        car = foot = bike = True
    mv = tags.get("motorcar") or tags.get("motor_vehicle") or tags.get("vehicle")
    if mv in YES:
        car = True
    elif mv in NO:
        car = False
    if tags.get("foot") in YES:
        foot = True
    elif tags.get("foot") in NO:
        foot = False
    if tags.get("bicycle") in YES or tags.get("vehicle") in YES:
        bike = True
    elif tags.get("bicycle") in NO or tags.get("vehicle") in NO:
        bike = False
    return car, foot, bike


# Turn restrictions (relations type=restriction)
# most specific key first: restriction:motorcar wins over a generic restriction
CAR_RESTRICTION_KEYS = ("restriction:motorcar", "restriction:motor_vehicle", "restriction:vehicle", "restriction")
BIKE_RESTRICTION_KEYS = ("restriction:bicycle", "restriction:vehicle", "restriction")


def is_restriction(tags):
    return tags.get("type") == "restriction" and any(k.startswith("restriction") and k != "restriction:conditional"
                                                     for k in tags)


def restriction(tags):
    """(kind, car, bike) for a restriction relation, or None.

    kind is "no" (the turn is forbidden) or "only" (every other turn is);
    car and bike say which modes it applies to. Walking is never restricted.
    """
    except_ = {v.strip() for v in tags.get("except", "").split(";")}

    def kind_for(keys):
        for k in keys:
            v = tags.get(k, "")
            if v.startswith("no_"):
                return "no"
            if v.startswith("only_"):
                return "only"
        return None

    car_kind = None if except_ & {"motorcar", "motor_vehicle", "vehicle"} else kind_for(CAR_RESTRICTION_KEYS)
    bike_kind = None if except_ & {"bicycle", "vehicle"} else kind_for(BIKE_RESTRICTION_KEYS)
    kind = car_kind or bike_kind
    if not kind or (car_kind and bike_kind and car_kind != bike_kind):
        return None
    return kind, car_kind == kind, bike_kind == kind
