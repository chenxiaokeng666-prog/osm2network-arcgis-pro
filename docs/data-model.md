# Data model

## Output geodatabase

```
<your>.gdb
└── OSM                      feature dataset (projected coordinate system)
    ├── Roads                line feature class, one feature per edge
    └── OSM_ND               network dataset
```

Names in *italics* below are tool defaults; you can change the feature dataset and network names.

## Roads fields

| Field | Type | Meaning |
|---|---|---|
| `osm_id` | Double | OSM way id the edge comes from |
| `highway` | Text | OSM `highway` class (`primary`, `residential`, `footway`, ...) |
| `name` | Text | OSM `name` |
| `ref` | Text | OSM `ref` (road number) |
| `oneway` | Text | Allowed car direction relative to the line: `FT` (with the line), `TF` (against), `B` (both) |
| `bike_oneway` | Text | Same for bicycles; honours `oneway:bicycle=no` and contra-flow `cycleway=opposite*` |
| `maxspeed_kph` | Double | Parsed OSM `maxspeed` in km/h (`mph` converted), empty if not tagged |
| `car_kph` | Double | Car speed used: class default, capped by `maxspeed` |
| `car_ok`, `foot_ok`, `bike_ok` | Short | 1 if the mode may use the edge. With **Keep Only the Largest Connected Network**, 0 also for edges outside that mode's largest connected network |
| `length_m` | Double | Geodesic length in metres |
| `car_min`, `walk_min`, `bike_min` | Double | Travel time in minutes; empty when the mode is not allowed |

Every way is split at each node it shares with another way, so streets connect only where they
really meet (the network uses end-point connectivity). Bridges and tunnels therefore do not
connect to roads they cross, because they share no node with them in OSM.

## Which ways are kept

A way is kept when it has a `highway` tag, is not an area (`area=yes`), and at least one mode may
use it.

| Mode | Allowed on | Blocked by |
|---|---|---|
| Driving | `motorway` to `service` classes, incl. `_link` roads and `living_street` | `access=no/private/...` unless `motor_vehicle`/`motorcar`/`vehicle=yes`; `service=emergency_access` |
| Walking | all car classes except motorways, plus `footway`, `pedestrian`, `path`, `steps`, `track`, `cycleway`, `bridleway`, `corridor`, `platform`; any way with `foot=yes` | `foot=no`, or `access=no/private/...` without `foot=yes` |
| Cycling | all car classes except motorways, plus `cycleway`, `path`, `track`; any way with `bicycle=yes`. Pushing (6 km/h) on `footway`, `pedestrian`, `platform`, `corridor` | `bicycle=no`, or `access=no/private/...` without `bicycle=yes` |

## Speeds

Default speeds follow the default OSRM car, foot and bicycle profiles in a simplified form. They are
plain Python tables in [`osm2network/rules.py`](../osm2network/rules.py).

| `highway` | Car km/h |
|---|---|
| motorway | 90 |
| motorway_link | 45 |
| trunk | 85 |
| trunk_link | 40 |
| primary | 65 |
| primary_link | 30 |
| secondary | 55 |
| secondary_link | 25 |
| tertiary | 40 |
| tertiary_link | 20 |
| unclassified, residential | 25 |
| service | 15 |
| living_street | 10 |

Walking is 5 km/h and cycling 15 km/h (6 km/h when pushing).

## Network dataset

| Attribute | Kind | Units | Source |
|---|---|---|---|
| `Length` | Cost | Meters | shape length (from Pro's default template) |
| `DriveTime` | Cost | Minutes | `car_min` |
| `WalkTime` | Cost | Minutes | `walk_min` |
| `BikeTime` | Cost | Minutes | `bike_min` |
| `Driving: Oneway` | Restriction | | `oneway` |
| `Driving: Not Allowed` | Restriction | | `car_ok` |
| `Walking: Not Allowed` | Restriction | | `foot_ok` |
| `Cycling: Oneway` | Restriction | | `bike_oneway` |
| `Cycling: Not Allowed` | Restriction | | `bike_ok` |

| Travel mode | Type | Impedance | Restrictions | U-turns |
|---|---|---|---|---|
| Driving | Automobile | DriveTime | Driving: Oneway, Driving: Not Allowed | at dead ends and intersections |
| Walking | Walk | WalkTime | Walking: Not Allowed | allowed |
| Cycling | Other | BikeTime | Cycling: Oneway, Cycling: Not Allowed | at dead ends and intersections |

## Not included (yet)

- Turn restrictions (`type=restriction` relations), turn penalties and traffic signal delays.
- Road hierarchy, historical or live traffic.
- Elevation (z-levels) and `layer` handling; connectivity comes only from shared OSM nodes.
- Vehicle dimension or weight limits (`maxheight`, `maxweight`, ...).

Ideas and pull requests for these are welcome; see [CONTRIBUTING.md](../CONTRIBUTING.md).
