# Performance

Measured in ArcGIS Pro 3.8 on one desktop PC with the pinned extracts of the
[OD benchmark](quality-and-benchmark.md) (Al Khobar: 118,143 edges; Riyadh: 328,780 edges) and
the scripts in `tests/arcgis/` (`perf_build.py`, `perf_solve.py`, `perf_variants.py`,
`perf_write.py`). Times are wall-clock seconds or milliseconds; they depend on the machine, so
compare rows, not absolute values.

## Building and updating the network

| Riyadh, 328,780 edges | Create | Update before v0.2 |
|---|---|---|
| Read OSM, split ways, speeds, connected network (before the faster reader) | 22 s | 24 s |
| Write edges, project, barriers and turns | 42 s | 39 s |
| Indexes, network dataset from the template | 9 s | |
| Delete the old roads (row by row, edit session) | | ~3,000 s |
| Append the new roads | | 296 s |
| Build Network | 72 s (two builds) | 867 s (incremental over the whole extent) |
| **Total** | **152 s** | **4,252 s** |

What changed:

- **Update** on a file geodatabase now saves the network's own template
  ([Create Template From Network Dataset](https://pro.arcgis.com/en/pro-app/latest/tool-reference/network-analyst/create-template-from-network-dataset.htm)),
  deletes the network dataset, empties the roads, barriers and turns with
  [Truncate Table](https://pro.arcgis.com/en/pro-app/latest/tool-reference/data-management/truncatetable.htm)
  ("improves performance over row-by-row deletion"; it does not take network datasets, so the
  network is removed first), loads the new roads and creates the network again from the template
  with the same name, then builds it once. Before, every road was deleted one by one in an edit
  session and the build then had to rebuild dirty areas covering the whole network. Enterprise
  geodatabases keep the in-place reload (Truncate Table does not support versioned data).
- **Create and Update** build once when the data has no turn restrictions. The second, full build
  is only needed to link turns (Update By Geometry marks no dirty areas).
- **Reading OSM** is faster in Python: node lookup by binary search and strongly connected
  components with `scipy.sparse.csgraph` (Riyadh: 24.7 s to 13.4 s for these stages).

## Solving

Al Khobar, Driving, 90 requests per configuration over 3 interleaved rounds, each request a new
solver on a network dataset layer (as a service solves it). p50 / p90 in milliseconds.

| Configuration | Network | Dissolved network |
|---|---|---|
| Route, 1 stop pair, no hierarchy | 58 / 99 | 60 / 99 |
| Route, no output line | 49 / 89 | 50 / 89 |
| Route with hierarchy | 44 / 52 | 50 / 64 |
| Route, solver opened on the catalog path instead of a layer | 127 / 170 | 131 / 169 |
| Closest Facility, 1 incident, 10 facilities | 70 / 134 | 66 / 125 |
| Service Area 5/10/15 min, standard polygons | 600 / 880 | 476 / 684 |
| Service Area, generalized polygons | 91 / 119 | 81 / 111 |
| Service Area, high-detail polygons | 3,519 / 4,997 | 3,199 / 4,702 |
| Service Area, dissolved overlaps | 1,248 / 1,780 | 965 / 1,372 |
| OD Cost Matrix 25 x 25, no lines | 7,003 / 7,185 | 6,924 / 7,127 |
| OD Cost Matrix 25 x 25, hierarchy | 698 / 732 | 864 / 917 |

Findings and the defaults that follow from them:

- **Hierarchy** makes OD cost matrices 10 times faster and cuts the slow tail of routes in half.
  Its routes cost on average 0.3% (OD) and 0.9% (Route) more than the exact ones. Esri: "It
  typically takes less time to compute a solution using a hierarchy"
  ([Hierarchy](https://pro.arcgis.com/en/pro-app/latest/help/analysis/networks/hierarchy.htm)).
  The Driving and Driving Distance travel modes use it; Walking and Cycling do not, as in Esri's
  own travel modes.
- **Generalized service area polygons** are 6.5 times faster than standard and 38 times faster
  than high detail. Esri: generalized polygons use the hierarchy "to produce results quickly" and
  barely differ from standard ones on urban street grids
  ([Make Service Area Analysis Layer](https://pro.arcgis.com/en/pro-app/latest/tool-reference/network-analyst/make-service-area-analysis-layer.htm)).
  The service definition written by **Publish OSM Routing Services** uses them; a request can
  still ask for standard or detailed polygons.
- **Open the network once.** A solver opened on a network dataset layer is twice as fast as one
  opened on the catalog path, as Esri's
  [network analysis](https://pro.arcgis.com/en/pro-app/latest/arcpy/network-analyst/performing-network-analysis.htm)
  page advises. Services do this already.
- **Dissolve Network** merges edges (Al Khobar -13%, Riyadh -43%) and makes service areas 12-23%
  faster, but does not help routes or closest facility, and its output must live in another
  geodatabase, which Update cannot reload. It is not a default.
