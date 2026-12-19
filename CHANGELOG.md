# Changelog

All notable changes are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- **Publish OSM Routing Services** tool: checks a network against the requirements of ArcGIS
  Enterprise routing services, then runs the portal's *Publish Routing Services* task (ArcGIS
  Enterprise 11.0 or later) or writes an offline service definition with the network analysis
  capability. Without portal details it writes the request and the portal steps only.
- Networks now support driving directions (street names from `name` and `ref`, a `RoadClass`
  descriptor), have a `Hierarchy` attribute from the highway class, and get a `TimeZoneID`
  attribute with a one-row `TimeZones` table from the new **Time Zone** parameter of Create OSM
  Network Dataset and 4. Build OSM Network Dataset (default `UTC`).
- Guide: [Publish routing services](docs/publish-routing-services.md).
- Barriers and turn restrictions: OSM `barrier=*` nodes on roads become `Roads_Barriers`, a
  junction source closed per mode (a bollard stops cars, a private gate stops everyone), and
  `type=restriction` relations with a via node become `Roads_Turns`, restricted turns for
  driving and cycling. Update OSM Network Dataset refills both.
- Barriers closed to a mode cut that mode's network in **Keep Only the Largest Connected
  Network**, so the roads behind a locked gate are closed instead of left unreachable.

## [0.1.1] - 2026-12-19

### Added
- Apache License 2.0 (`LICENSE`), included in the release ZIP, with a licence badge in the README.
- Badges at the top of the README: release, ArcGIS Pro versions, Network Analyst, Python,
  platform and data licence.
- Download button at the top of the README. Each release also carries the ZIP under a fixed
  name, `osm2network-arcgis-pro.zip`, so the button always gets the latest version.

- Dependabot keeps the GitHub Actions up to date.
- Issue form links for private security reports and the user guide; supported versions in
  `SECURITY.md`.

### Changed
- The release workflow runs the tests before it publishes, and only its job can write to the
  repository. CI cancels outdated runs and has a 10-minute limit.
- The bug report form lists the current tool names.
- The Release badge shows the latest release automatically.
- The README says where to put the OpenStreetMap attribution.
- Tests and CI use the roads of central Amsterdam (`tests/data/amsterdam-centre-roads.osm.pbf`,
  1 MB, committed) instead of downloading the Monaco extract. Amsterdam had the most complete road
  tags of eight cities compared. New tests check every edge against the tags of its OSM way
  (access per mode, one-way and contraflow cycling, maxspeed, travel times).

## [0.1.0] - 2026-12-19

First release.

### Added
- Python toolbox `OSM2Network.pyt` with seven geoprocessing tools:
  - **Create OSM Network Dataset**: builds a ready-to-use network dataset from an OSM file.
  - **Update OSM Network Dataset**: reloads the roads of a network made by the toolbox from a
    newer OSM file and rebuilds it, keeping its name, attributes and travel modes.
  - **Check OSM Network**: solves random routes per travel mode and reports the success rate.
  - Step by step: **1. Download OSM Extract**, **2. Import OSM Roads**,
    **3. Add OSM Attribute Indexes** and **4. Build OSM Network Dataset**.
- Built-in readers for `.osm.pbf` and `.osm` files; nothing to install in ArcGIS Pro.
- Network template with DriveTime, WalkTime and BikeTime costs, one-way and access restrictions,
  and the Driving, Walking and Cycling travel modes, built from a template that the running
  ArcGIS Pro exports.
- **Keep Only the Largest Connected Network** option (on by default): each travel mode is closed
  on edges outside its largest strongly connected network, so random routes on the Al Khobar
  example solve 150 of 150.
- Downloadable ZIP attached to each GitHub release, built by `tools/build_zip.py`.
- User guide with a screenshot of every step, README, and reference pages for the data model and
  the internals.
- Unit tests (OSM readers, tag rules, edges, connected-network filter, template builder against a
  template exported by ArcGIS Pro 3.7, ZIP build), an ArcGIS Pro smoke test covering create,
  check and update, and GitHub Actions CI.

[Unreleased]: https://github.com/iiiMohammed/osm2network-arcgis-pro/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/iiiMohammed/osm2network-arcgis-pro/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/iiiMohammed/osm2network-arcgis-pro/releases/tag/v0.1.0
