# Traffic profiles (time of day)

Without traffic data, a network built from OpenStreetMap gives free-flow travel times: the
time with no other cars on the road. A route planned for the evening rush is then too
optimistic.

The **Traffic Profiles (CSV)** parameter of **Create OSM Network Dataset** and
**4. Build OSM Network Dataset** adds historical traffic to the network, in the format that
ArcGIS Pro documents ([Esri, Historical traffic][esri-hist]). **The toolbox ships no traffic
data.** You supply a CSV from a source you are licensed to use: your own probe or GPS data, a
traffic survey, or a licensed vendor product.

## The CSV

One row per weekday and hour, 168 rows in all:

| Column | Values |
|---|---|
| `day` | `Sunday` .. `Saturday` (or `Sun` .. `Sat`, or `1` .. `7` with Sunday = 1) |
| `hour` | `0` .. `23`, local time of the roads |
| `speed_factor` | Greater than 0 and at most 1: observed speed / free-flow speed |

Instead of `speed_factor` you can give `congestion_pct`: the extra travel time over free
flow, in percent, as the TomTom Traffic Index defines its congestion level
([TomTom, About][tt-about]). The tool converts it with
`speed_factor = 1 / (1 + congestion_pct / 100)`, since for a fixed distance speed is inversely
proportional to time.

```
day,hour,speed_factor
Sunday,0,1.0
Sunday,1,1.0
...
Saturday,23,1.0
```

[`examples/traffic_profile_template.csv`](../examples/traffic_profile_template.csv) has all 168
rows at 1.0 (free flow). Copy it and fill in your values. The tool stops with the line number
if a day or hour is missing, repeated or out of range.

ArcGIS stores a speed factor between 0 and 1 for each equal time slice of the day
([Esri][esri-hist], "Profiles table"). The CSV gives one value per hour, so the profiles have
24 slices of 60 minutes (`SpeedFactor_0000` to `SpeedFactor_2300`).

## What the network gets

- **`OSM_DailyProfiles`**: seven rows, one per weekday (ObjectID 1 Sunday to 7 Saturday), with the
  24 hourly speed factors and a `ProfileName` (the CSV file name and the day).
- **`OSM_Roads_DailyProfiles`**: the Streets-Profiles join table. One row per road edge and
  driving direction: `EdgeFCID` (the geodatabase ID, DSID, of the roads feature class), `EdgeFID`, `EdgeFrmPos` and
  `EdgeToPos` (0 to 1 is the digitized direction), the free-flow speed in km/h as
  `FreeflowKPH` (the `Length` attribute's shape length / `DriveTime`, so free flow equals
  `DriveTime`), and `PROFILE_1`
  (Sunday) to `PROFILE_7` (Saturday). The base is a speed, as in Esri's tutorial data: in Pro 3.8
  tests a base travel time field was silently ignored.
- **`TravelTime`**: a time-aware cost read by ArcGIS Pro's Edge Traffic evaluator.
  - With a departure time, a route uses the factor of that hour on that weekday.
  - Without a time, it equals `DriveTime` (free flow).
  - The **Driving** travel mode uses it. **Driving Distance** reports it as the time.
  - Turn delays are added to it as they are to `DriveTime`; traffic does not scale them.
- `WeekdayFallbackTravelTime` and `WeekendFallbackTravelTime` (equal to `DriveTime`), which the
  evaluator uses where an edge has no profile.

Every driving edge gets the same profile for a weekday, so the CSV should describe the area of
the network as a whole, for example a city-wide average. Build the network from an extract of
that area.

Set the **Time Zone** of the roads (for example `Arab Standard Time`): the hours in the CSV are
local hours. The tool warns when the time zone is left at `UTC`.

**Update OSM Network Dataset** rewrites the rows of `OSM_Roads_DailyProfiles` for the new roads
and keeps the profiles. (The tables cannot be deleted while the network uses them.)

## Solving with a time

In the Route, OD Cost Matrix, Closest Facility or Service Area settings, set the
**Arrive/Depart Date-Time**. In Python:

```python
route = arcpy.nax.Route(nd)
route.travelMode = arcpy.nax.GetTravelModes(nd)["Driving"]
route.timeOfDay = datetime.datetime(2026, 12, 20, 17, 30)   # a Sunday
route.timeZone = arcpy.nax.TimeZoneUsage.LocalTimeAtLocations
```

## Limits

- Traffic profiles work in file geodatabases. Enterprise geodatabases are not supported yet.
- One profile per weekday describes an area-wide average. A single road can be much worse or
  better. Live incidents, events and road works are not modelled.
- The network's free-flow time is `DriveTime`, from OSM speed limits and the speed profile. If
  your factors are measured against another free-flow speed, the typical times differ too.
- Do not derive profiles from Google Maps times: its terms forbid using its results to build or
  check other map data. Check the licence of any traffic source before you use it.

## Sources

- Esri, Historical traffic (profiles table, join table fields, speed factors): [esri-hist]
- Esri, Support traffic (ArcGIS Pro 3.8):
  https://doc.esri.com/en/arcgis-pro/latest/help/analysis/networks/support-traffic.html
- TomTom Traffic Index, definition of the congestion level: [tt-about]

[esri-hist]: https://desktop.arcgis.com/en/arcmap/latest/extensions/network-analyst/traffic-historical-10-1-and-later.htm
[tt-about]: https://www.tomtom.com/traffic-index/about/
