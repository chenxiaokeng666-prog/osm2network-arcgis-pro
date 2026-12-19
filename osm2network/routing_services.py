"""Publish a network dataset as ArcGIS Enterprise routing services.

ArcGIS Enterprise 11.0 and later publish the standard routing services (the
GPServer and NAServer services listed under Organization > Settings >
Utility services > Directions and Routing) from a network dataset with the
``Publish Routing Services`` task of the ``System/PublishingTools`` service.
That is the same task the portal runs for "Configure routing services >
A network dataset", and it registers the services as the portal's routing
utility services.

This module holds the parts that do not need arcpy, so they can be tested
anywhere: the readiness checks that mirror the task's own checks, the
relative path of the network in its data store, and a small REST client for
the task. Standard library only.
"""
import json
import posixpath
import time
import urllib.error
import urllib.parse
import urllib.request

SOLVERS = ("Route", "ClosestFacility", "ServiceArea", "OriginDestinationCostMatrix",
           "Location-Allocation", "VehicleRoutingProblem", "LastMileDelivery")
DEFAULT_SOLVERS = SOLVERS
PUBLISH_TASK = "System/PublishingTools/GPServer/Publish Routing Services"
TOKEN_MINUTES = 180  # the task asks for a token valid for at least 120 minutes

TIME_UNITS = {"Seconds", "Minutes", "Hours", "Days"}
DISTANCE_UNITS = {"Inches", "Feet", "Yards", "Miles", "Millimeters", "Centimeters", "Meters",
                  "Kilometers", "NauticalMiles", "Decimeters"}


def _unit(u):
    """'esriNAUMinutes' or 'Minutes' -> 'Minutes'."""
    u = str(u or "")
    return u[len("esriNAU"):] if u.startswith("esriNAU") else u


def readiness(info):
    """Check a network description against what Publish Routing Services needs.

    ``info`` is a dict with:

    * ``attributes``: list of ``{"name", "usage", "units"}`` (usage is ``Cost``,
      ``Restriction``, ``Descriptor`` or ``Hierarchy``),
    * ``travel_modes``: list of ``{"name", "impedance", "time", "distance"}``,
    * ``directions``: whether the network supports directions,
    * ``time_zone``: the time zone attribute name or empty,
    * ``geodatabase``: whether the network is stored in a geodatabase.

    Returns a list of ``(level, code, message)`` where level is ``ERROR`` or
    ``WARNING`` and code is the ArcGIS Enterprise message code.
    """
    out = []
    costs = [a for a in info.get("attributes", []) if a.get("usage") == "Cost"]
    time_costs = {a["name"] for a in costs if _unit(a.get("units")) in TIME_UNITS}
    dist_costs = {a["name"] for a in costs if _unit(a.get("units")) in DISTANCE_UNITS}
    names = {a["name"] for a in info.get("attributes", [])}
    modes = info.get("travel_modes", [])

    if not info.get("geodatabase", True):
        out.append(("ERROR", 30270, "The network dataset is not stored in a geodatabase."))
    if not info.get("directions"):
        out.append(("ERROR", 30055, "The network dataset does not support directions."))
    if not modes:
        out.append(("ERROR", 30253, "The network dataset has no travel modes."))
    if not time_costs:
        out.append(("ERROR", 30266, "The network dataset has no time-based cost attribute."))
    if not dist_costs:
        out.append(("ERROR", 30267, "The network dataset has no distance-based cost attribute."))
    if not info.get("time_zone"):
        out.append(("ERROR", 30353, "The network dataset has no time zone attribute."))
    if modes and not any(m.get("time") in time_costs and m.get("distance") in dist_costs for m in modes):
        out.append(("ERROR", 30358, "No travel mode has both a time-based and a distance-based attribute."))
    if not any(a.get("usage") == "Hierarchy" for a in info.get("attributes", [])):
        out.append(("WARNING", 0, "The network dataset has no hierarchy; long routes solve more slowly."))
    if "WalkTime" not in names and not any(m.get("type") == "WALK" for m in modes):
        out.append(("WARNING", 30272, "No WalkTime cost attribute or walking travel mode."))
    if "TruckTravelTime" not in names and not any(m.get("type") == "TRUCK" for m in modes):
        out.append(("WARNING", 30271, "No TruckTravelTime cost attribute or truck travel mode: "
                                      "do not use the Truck Time impedance with these services."))
    return out


def relative_path(network_path, datastore_root):
    """Path of a network dataset relative to a folder data store, as the task wants it.

    ``C:\\data\\osm\\Khobar.gdb\\OSM\\OSM_ND`` in a data store that points at
    ``C:\\data`` gives ``/osm/Khobar.gdb/OSM/OSM_ND``.
    """
    def parts(p):
        return [x for x in p.replace("\\", "/").split("/") if x]

    net, root = parts(network_path), parts(datastore_root)
    if [p.lower() for p in net[:len(root)]] != [p.lower() for p in root] or len(net) <= len(root):
        raise ValueError("%s is not inside the data store folder %s" % (network_path, datastore_root))
    return "/" + posixpath.join(*net[len(root):])


def publish_request(datastore_id, path, service_folder="Routing", solvers=DEFAULT_SOLVERS):
    """Form fields for the Publish Routing Services submitJob request (without the token)."""
    if not datastore_id:
        raise ValueError("A data store item ID is required.")
    if not path.startswith("/"):
        raise ValueError("The network path in the data store must start with '/': " + path)
    if not service_folder or service_folder.strip("/") == "":
        raise ValueError("Routing services cannot be published to the root folder.")
    bad = [s for s in solvers if s not in SOLVERS + ("SnapToRoads",)]
    if bad:
        raise ValueError("Unknown solver types: " + ", ".join(bad))
    return {
        "networkDataset": json.dumps({"datastoreId": datastore_id, "path": path}),
        "serviceFolder": service_folder,
        "solverTypes": json.dumps(list(solvers)),
        "f": "json",
    }


class RestError(Exception):
    pass


class Client(object):
    """Minimal ArcGIS REST client for the Publish Routing Services task."""

    def __init__(self, portal_url, server_url, opener=None, timeout=120):
        self.portal_url = portal_url.rstrip("/")
        self.server_url = server_url.rstrip("/")
        self.referer = self.portal_url
        self.token = None
        self.timeout = timeout
        self._open = opener or urllib.request.urlopen

    def _post(self, url, fields):
        data = dict(fields)
        if self.token:
            data["token"] = self.token
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode("utf-8"),
                                     headers={"Referer": self.referer,
                                              "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with self._open(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise RestError("HTTP %s from %s" % (e.code, url)) from None
        try:
            out = json.loads(body)
        except ValueError:
            raise RestError("Unexpected answer from %s" % url) from None
        if isinstance(out, dict) and "error" in out:
            err = out["error"]
            details = "; ".join(err.get("details") or [])
            raise RestError(("%s %s %s" % (err.get("code", ""), err.get("message", ""), details)).strip())
        return out

    def sign_in(self, username, password, minutes=TOKEN_MINUTES):
        out = self._post(self.portal_url + "/sharing/rest/generateToken",
                         {"username": username, "password": password, "client": "referer",
                          "referer": self.referer, "expiration": minutes, "f": "json"})
        if "token" not in out:
            raise RestError("The portal did not return a token.")
        self.token = out["token"]
        expires = out.get("expires")
        if expires:
            left = (int(expires) / 1000.0 - time.time()) / 60.0
            if left < 120:
                raise RestError("The portal gives tokens valid for %d minutes; Publish Routing Services needs "
                                "at least 120. Raise the maximum token duration first." % left)
        return self.token

    def task_url(self):
        return "%s/rest/services/%s" % (self.server_url, urllib.parse.quote(PUBLISH_TASK))

    def submit(self, fields):
        out = self._post(self.task_url() + "/submitJob", fields)
        if "jobId" not in out:
            raise RestError("The publishing task did not return a job ID.")
        return out["jobId"]

    def wait(self, job_id, log=print, poll=10, max_minutes=180, sleep=time.sleep):
        url = "%s/jobs/%s" % (self.task_url(), job_id)
        seen = 0
        deadline = time.time() + max_minutes * 60
        while True:
            out = self._post(url, {"f": "json", "returnMessages": "true"})
            msgs = out.get("messages", [])
            for m in msgs[seen:]:
                log("%s: %s" % (m.get("type", "").replace("esriJobMessageType", ""), m.get("description", "")))
            seen = len(msgs)
            status = out.get("jobStatus", "")
            if status == "esriJobSucceeded":
                return out
            if status in ("esriJobFailed", "esriJobCancelled", "esriJobTimedOut"):
                raise RestError("Publish Routing Services ended with " + status)
            if time.time() > deadline:
                raise RestError("Gave up waiting for job %s; check it in the server's job directory." % job_id)
            sleep(poll)


def portal_steps(network_path, datastore_hint, service_folder):
    """Plain-text steps for publishing from the portal website instead."""
    return "\n".join([
        "Publish from the portal website (ArcGIS Enterprise 11.0 or later):",
        "1. Copy the file geodatabase that holds %s to the same folder on every machine of" % network_path,
        "   the ArcGIS Server site that will host the services (the server needs a Network Analyst license).",
        "2. In the portal, Content > New item > Data store > Folder: register that folder (%s)." % datastore_hint,
        "3. Organization > Settings > Utility services > Directions and Routing > Configure routing services.",
        "4. Choose 'A network dataset that I'd like to publish', pick the data store item and the server,",
        "   and enter the network dataset relative path shown above.",
        "5. Service folder: %s. Keep every service type on. Click Publish Routing Services." % service_folder,
        "The portal fills in every routing utility service URL when it finishes.",
        "Leave the Traffic map image layer empty: OpenStreetMap has no live traffic.",
    ])
