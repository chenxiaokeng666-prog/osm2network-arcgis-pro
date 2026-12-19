# Data model

## Output geodatabase

```
<your>.gdb
├── TimeZones                table, one row: the network's time zone (when set)
└── OSM                      feature dataset (projected coordinate system)
    ├── Roads                line feature class, one feature per edge
    ├── Roads_Barriers       point feature class, barrier nodes on the roads (junction source)
    ├── Roads_Turns          turn feature class, restricted turns (turn source)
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
| `RoadClass` | Descriptor | | `highway`: 2 motorway/trunk, 3 links, 6 primary/secondary, 1 other (used by directions) |
| `Hierarchy` | Hierarchy | | `highway`: 1 motorway/trunk, 2 primary/secondary, 3 other (links take their road's level) |
| `TimeZoneID` | Descriptor | | constant 1, the row of the `TimeZones` table (only when a time zone is set) |

Directions read street names from `name`, then `ref`. The **Time Zone** parameter writes a
one-row `TimeZones` table (field `MSTIMEZONE`, a Windows time zone name such as
`Arab Standard Time`) at the root of the geodatabase; all networks in one geodatabase share it.
The travel modes do not use the hierarchy, so routes stay exact; it is there for clients and
services that ask for it.

| Travel mode | Type | Impedance | Restrictions | U-turns |
|---|---|---|---|---|
| Driving | Automobile | DriveTime | Driving: Oneway, Driving: Not Allowed | at dead ends and intersections |
| Walking | Walk | WalkTime | Walking: Not Allowed | allowed |
| Cycling | Other | BikeTime | Cycling: Oneway, Cycling: Not Allowed | at dead ends and intersections |

## Barriers

OSM nodes tagged `barrier=*` that lie on a road become points in `Roads_Barriers`, and the roads
are split there so each barrier sits on an edge end. The `Not Allowed` restriction of a mode
stops at a barrier whose `*_ok` field is 0.

| Field | Meaning |
|---|---|
| `osm_id`, `barrier`, `access` | OSM node id and tags |
| `car_ok`, `foot_ok`, `bike_ok` | 1 when the mode may pass |

| Barrier | Car | Walk | Bicycle |
|---|---|---|---|
| `gate`, `lift_gate`, `swing_gate`, `toll_booth`, `border_control`, `entrance`, `height_restrictor`, other | yes | yes | yes |
| `bollard`, `block`, `jersey_barrier`, `kerb`, `chain`, `cycle_barrier`, `bus_trap`, `motorcycle_barrier`, `planter`, `rope`, `log`, `spikes`, `sump_buster` | no | yes | yes |
| `stile`, `turnstile`, `full-height_turnstile`, `kissing_gate` | no | yes | no |
| `fence`, `wall`, `debris`, `yes` | no | no | no |

Node tags override the table: `access=no|private|...` or `locked=yes` closes the barrier to all
modes (a gated compound), `access=yes` opens it, and `motor_vehicle`/`motorcar`/`vehicle`, `foot`
and `bicycle` set each mode. A `kerb=lowered|flush|no` and a `bollard=rising` let every mode
through.

A barrier closed to a mode also cuts that mode's network when **Keep connected** is on, so the
roads behind a locked gate are closed to that mode instead of becoming an unreachable island.
Gates have no time delay yet.

## Turn restrictions

Relations tagged `type=restriction` with a `from` way, a `via` node and a `to` way become turn
features in `Roads_Turns`, linked to the edges with **Update By Geometry**:

- `no_*` (`no_left_turn`, ...): the turn from the `from` edge to the `to` edge. A `no_u_turn`
  whose `from` and `to` are the same way is a U-turn turn feature on that edge.
- `only_*` (`only_straight_on`, ...): every other turn from the `from` edge at the via node,
  including the U-turn back onto the `from` edge.

`restriction:motorcar`, `restriction:bicycle` (which win over a plain `restriction`) and `except=bicycle` (or `motorcar`, `vehicle`) set
which modes a restriction applies to (fields `car_r` and `bike_r`); walking is never restricted.
The `Driving: Not Allowed` and `Cycling: Not Allowed` restrictions are evaluated on the turns.
Left out, and counted in the tool messages: restrictions with a via way, restrictions whose
`from` or `to` way passes through the via node instead of ending there, and
`restriction:conditional`.

## Not included (yet)

- Turn restrictions with a via way, conditional restrictions, turn penalties and traffic signal delays.
- Historical or live traffic.
- Elevation (z-levels) and `layer` handling; connectivity comes only from shared OSM nodes.
- Vehicle dimension or weight limits (`maxheight`, `maxweight`, ...).

Ideas and pull requests for these are welcome; see [CONTRIBUTING.md](../CONTRIBUTING.md).
