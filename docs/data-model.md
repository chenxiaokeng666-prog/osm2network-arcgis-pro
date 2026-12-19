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

In an enterprise geodatabase the names are qualified by the owner (for example
`OWNER.Roads`) and the feature dataset is registered as traditional versioned, see
[Enterprise geodatabases](enterprise-geodatabases.md).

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
| `maxspeed_kph` | Double | Parsed OSM `maxspeed` in km/h (`mph`/`knots` converted, lowest of a `;` list, zone codes such as `SA:urban`, else lower of `maxspeed:forward/backward`), empty if not tagged |
| `car_kph` | Double | Car speed used (see [Speeds](#speeds)) |
| `car_ok`, `foot_ok`, `bike_ok` | Short | 1 if the mode may use the edge. With **Keep Only the Largest Connected Network**, 0 also for edges outside that mode's largest connected network |
| `car_prv`, `foot_prv`, `bike_prv` | Short | 1 if the edge is private for that mode (`private`, `destination`, `delivery`, `customers`, `permit`, `residents`): usable, but avoided |
| `length_m` | Double | Geodesic length in metres |
| `car_min`, `walk_min`, `bike_min` | Double | Travel time in minutes; empty when the mode is not allowed |

Every way is split at each node it shares with another way, so streets connect only where they
really meet (the network uses end-point connectivity). Bridges and tunnels therefore do not
connect to roads they cross, because they share no node with them in OSM.

## Which ways are kept

A way is kept when it has a `highway` tag and at least one mode may use it. Areas (`area=yes`) are
left out, except pedestrian squares (`highway=pedestrian|footway|platform` + `area=yes`), which are
walked (and cycled, pushing) along their outline.

The most specific access tag wins: for cars `motorcar`, then `motor_vehicle`, `vehicle`,
`access`; for bicycles `bicycle`, then `vehicle`, `access`; for walking `foot`, then `access`.

| Value of that tag | Effect |
|---|---|
| `no`, `agricultural`, `forestry`, `emergency`, `military`, `use_sidepath` | closed to the mode |
| `psv`, `bus`, `taxi` | closed to cars and bicycles (bus and taxi roads); walking is not affected |
| `private`, `destination`, `delivery`, `customers`, `permit`, `residents` | open but **avoided**: routes can start or end there (addresses in gated compounds), but do not cut through (`*_prv` fields, `Avoid Private Roads` restrictions) |
| `yes`, `designated`, `permissive`, `official` | open, even on a class the mode does not use by default |

| Mode | Allowed on | Also closed by |
|---|---|---|
| Driving | `motorway` to `service` classes, incl. `_link` roads and `living_street` | `service=emergency_access`, `oneway=reversible` |
| Walking | all car classes except motorways, plus `footway`, `pedestrian`, `path`, `steps`, `track`, `cycleway`, `bridleway`, `corridor`, `platform`; any way with `foot=yes` | `motorroad=yes` (expressways) unless `foot=yes` |
| Cycling | all car classes except motorways, plus `cycleway`, `path`, `track`; any way with `bicycle=yes`. Pushing (6 km/h) on `footway`, `pedestrian`, `platform`, `corridor`, pedestrian squares and `bicycle=dismount` | `motorroad=yes` unless `bicycle=yes` |

## Speeds

Car speeds come from a **Car Speed Profile** (a parameter of Create OSM Network Dataset, Update
OSM Network Dataset and 1. Import OSM Roads). Each profile has, per road class, a **default**
used when the way has no `maxspeed`, and a **ceiling**. A tagged `maxspeed` gives
**0.8 × maxspeed**, or **0.92 × maxspeed** from 100 km/h (traffic keeps close to the limit on
fast roads, while urban roads also lose time at junctions; OSRM uses 0.8), never above
the ceiling, which also guards against mistags such as `maxspeed=90` on a residential street.
`maxspeed=none` gives the ceiling. Then `service=parking_aisle|driveway|alley|drive-through` is
halved and roundabouts are limited to 25 km/h; the minimum is 5 km/h. The tables are in
[`osm2network/rules.py`](../osm2network/rules.py) (`SPEED_PROFILES`).

| `highway` | Generic default | Generic ceiling | Saudi Arabia default | Saudi Arabia ceiling |
|---|---|---|---|---|
| motorway | 90 | 120 | 90 | 120 |
| motorway_link | 45 | 70 | 50 | 60 |
| trunk | 85 | 110 | 70 | 100 |
| trunk_link | 40 | 60 | 40 | 50 |
| primary | 65 | 90 | 55 | 80 |
| primary_link | 30 | 50 | 30 | 40 |
| secondary | 55 | 80 | 45 | 65 |
| secondary_link | 25 | 45 | 30 | 40 |
| tertiary | 40 | 65 | 35 | 55 |
| tertiary_link | 20 | 40 | 30 | 40 |
| unclassified | 25 | 55 | 30 | 50 |
| residential | 25 | 45 | 25 | 40 |
| living_street | 10 | 15 | 10 | 10 |
| service | 15 | 25 | 15 | 15 |

*Generic* defaults are those of the OSRM car profile. *Saudi Arabia* follows the legal limits
(urban 50, rural 120, some highways 140 km/h) and observed city speeds (OpenStreetMapSpeeds,
SA and Eastern Province), which are well below the limits. Add a profile for your country by
adding a table to `SPEED_PROFILES`.

Walking is 5 km/h and cycling 15 km/h (6 km/h when pushing).

## Network dataset

| Attribute | Kind | Units | Source |
|---|---|---|---|
| `Length` | Cost | Meters | shape length (from Pro's default template) |
| `DriveTime` | Cost | Minutes | `car_min`; turns: Turn Category evaluator (see below) |
| `WalkTime` | Cost | Minutes | `walk_min` |
| `BikeTime` | Cost | Minutes | `bike_min` |
| `Driving: Oneway` | Restriction | | `oneway` |
| `Driving: Not Allowed` | Restriction | | `car_ok` |
| `Walking: Not Allowed` | Restriction | | `foot_ok` |
| `Cycling: Oneway` | Restriction | | `bike_oneway` |
| `Cycling: Not Allowed` | Restriction | | `bike_ok` |
| `Driving: Avoid Private Roads` | Restriction (avoid high, ×5) | | `car_prv` |
| `Walking: Avoid Private Roads` | Restriction (avoid high, ×5) | | `foot_prv` |
| `Cycling: Avoid Private Roads` | Restriction (avoid high, ×5) | | `bike_prv` |
| `RoadClass` | Descriptor | | `highway`: 2 motorway/trunk, 3 links, 6 primary/secondary, 1 other (used by directions) |
| `Hierarchy` | Hierarchy | | `highway`: 1 motorway/trunk, 2 primary/secondary, 3 other (links take their road's level) |
| `TimeZoneID` | Descriptor | | constant 1, the row of the `TimeZones` table (only when a time zone is set) |

**Turn delays.** `DriveTime` adds turn delays (ArcGIS Pro's Turn Category evaluator) at every
turn between two roads, by turn angle and by road category from the `Hierarchy` attribute,
asymmetric for right-hand traffic like OSRM's turn model: right 2 s (3 s onto a major road),
left 7 s (12 s from a local street onto a major road), straight across a major road 5-6 s, and
U-turns 20 s. U-turns are not made prohibitive because a median U-turn is often the only legal
way to turn left on Saudi divided roads.
This keeps driving routes off zig-zag paths through residential grids and makes times more
realistic. Walking, cycling and Driving Distance have no turn delays.

Directions read street names from `name`, then `ref`. The **Time Zone** parameter writes a
one-row `TimeZones` table (field `MSTIMEZONE`, a Windows time zone name such as
`Arab Standard Time`) at the root of the geodatabase; all networks in one geodatabase share it.
The travel modes do not use the hierarchy, so routes stay exact; it is there for clients and
services that ask for it.

| Travel mode | Type | Impedance | Restrictions | U-turns |
|---|---|---|---|---|
| Driving | Automobile | DriveTime | Driving: Oneway, Driving: Not Allowed, Driving: Avoid Private Roads | at dead ends and intersections |
| Driving Distance | Automobile | Length (time: DriveTime) | as Driving | at dead ends and intersections |
| Walking | Walk | WalkTime | Walking: Not Allowed, Walking: Avoid Private Roads | allowed |
| Cycling | Other | BikeTime | Cycling: Oneway, Cycling: Not Allowed, Cycling: Avoid Private Roads | at dead ends and intersections |

## Barriers

OSM nodes tagged `barrier=*` that lie on a road become points in `Roads_Barriers`, and the roads
are split there so each barrier sits on an edge end. The `Not Allowed` restriction of a mode
stops at a barrier whose `*_ok` field is 0.

| Field | Meaning |
|---|---|
| `osm_id`, `barrier`, `osm_access` | OSM node id and tags (`osm_access` is the `access` tag; networks made by 0.1.x call this field `access`, which Oracle does not allow) |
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

- Turn restrictions with a via way, conditional restrictions and traffic signal delays.
- Historical or live traffic.
- Elevation (z-levels) and `layer` handling; connectivity comes only from shared OSM nodes.
- Vehicle dimension or weight limits (`maxheight`, `maxweight`, ...).
- `access:conditional`, `opening_hours` and other time-dependent access: ArcGIS Pro has no
  time-dependent restriction evaluator.

Ideas and pull requests for these are welcome; see [CONTRIBUTING.md](../CONTRIBUTING.md).
