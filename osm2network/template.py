"""Turn a plain network dataset template into the OSM routing template.

ArcGIS Pro exports a template for a plain network (Length only) with
CreateTemplateFromNetworkDataset. This module adds to that XML:

* cost attributes DriveTime, WalkTime, BikeTime (minutes, from the edge fields),
* restrictions for one-way streets and per-mode access,
* three travel modes (Driving, Walking, Cycling).

Working on Pro's own export keeps the XML in the exact schema of the running
Pro version. Standard library only.
"""
import json
from xml.sax.saxutils import escape

FS = "{68055FC4-37D5-4BD0-81A5-CD177A29759C}"   # Field Script evaluator
CONST = "{318C4B91-F5D2-467A-996C-0AB51B0D8FF2}"  # Constant evaluator
PRELOGIC = "def v(x):\n    return x if x is not None else 0.0"

COSTS = [("DriveTime", "!car_min!"), ("WalkTime", "!walk_min!"), ("BikeTime", "!bike_min!")]
# name -> (expression along digitized, expression against digitized)
RESTR = [
    ("Driving: Oneway", "!oneway! == 'TF'", "!oneway! == 'FT'"),
    ("Driving: Not Allowed", "!car_ok! != 1", "!car_ok! != 1"),
    ("Walking: Not Allowed", "!foot_ok! != 1", "!foot_ok! != 1"),
    ("Cycling: Not Allowed", "!bike_ok! != 1", "!bike_ok! != 1"),
    ("Cycling: Oneway", "!bike_oneway! == 'TF'", "!bike_oneway! == 'FT'"),
]


def prop(key, vtype, value):
    return ("<PropertySetProperty xsi:type='typens:PropertySetProperty'><Key>%s</Key>"
            "<Value xsi:type='%s'>%s</Value></PropertySetProperty>" % (key, vtype, escape(str(value))))


def pset(*props):
    return ("<NetworkEvaluatorData xsi:type='typens:PropertySet'><PropertyArray "
            "xsi:type='typens:ArrayOfPropertySetProperty'>%s</PropertyArray></NetworkEvaluatorData>" % "".join(props))


def attr(i, name, units, dtype, usage, restriction):
    params = ("<NetworkAttributeParameter xsi:type='typens:NetworkAttributeParameter'><Name>Restriction Usage</Name>"
              "<VarType>5</VarType><Value xsi:type='xs:double'>-1</Value><DefaultValue xsi:type='xs:double'>-1</DefaultValue>"
              "<ParameterUsageType>esriNAPUTRestriction</ParameterUsageType></NetworkAttributeParameter>") if restriction else ""
    return ("<EvaluatedNetworkAttribute xsi:type='typens:EvaluatedNetworkAttribute'><ID>%d</ID><Name>%s</Name>"
            "<Units>%s</Units><DataType>%s</DataType><UsageType>%s</UsageType><UserData xsi:nil='true'/>"
            "<UseByDefault>false</UseByDefault><AttributeParameters xsi:type='typens:ArrayOfNetworkAttributeParameter'>%s"
            "</AttributeParameters><TimeAware>false</TimeAware></EvaluatedNetworkAttribute>"
            % (i, escape(name), units, dtype, usage, params))


def default_assign(name, vtype, value, elem):
    return ("<NetworkAssignment xsi:type='typens:NetworkAssignment'><IsDefault>true</IsDefault><ID>-1</ID>"
            "<NetworkAttributeName>%s</NetworkAttributeName><NetworkElementType>%s</NetworkElementType>"
            "<NetworkEvaluatorCLSID>%s</NetworkEvaluatorCLSID><NetworkEdgeDirection>esriNEDNone</NetworkEdgeDirection>%s"
            "</NetworkAssignment>"
            % (escape(name), elem, CONST, pset(prop("Version", "xs:short", 1), prop("ConstantValue", vtype, value))))


def source_assign(name, direction, expr, prelogic="", source="roads"):
    return ("<NetworkAssignment xsi:type='typens:NetworkAssignment'><IsDefault>false</IsDefault><ID>-1</ID>"
            "<NetworkAttributeName>%s</NetworkAttributeName><NetworkSourceName>%s</NetworkSourceName>"
            "<NetworkEvaluatorCLSID>%s</NetworkEvaluatorCLSID><NetworkEdgeDirection>%s</NetworkEdgeDirection>%s"
            "</NetworkAssignment>" % (escape(name), escape(source), FS, direction,
                                      pset(prop("Version", "xs:short", 2), prop("Expression", "xs:string", expr),
                                           prop("PreLogic", "xs:string", prelogic), prop("Language", "xs:string", "Python"))))


def travel_mode(name, ttype, imp, restrictions, uturn):
    params = [{"attributeName": r[0], "parameterName": "Restriction Usage", "value": -1} for r in RESTR]
    return json.dumps({"name": name, "type": ttype, "description": "OpenStreetMap %s" % name.lower(),
                       "impedanceAttributeName": imp, "timeAttributeName": imp, "distanceAttributeName": "Length",
                       "restrictionAttributeNames": restrictions, "attributeParameterValues": params,
                       "useHierarchy": False, "uturnAtJunctions": uturn,
                       "simplificationTolerance": None, "simplificationToleranceUnits": "esriMeters"},
                      separators=(",", ":"))


MODES = [
    travel_mode("Driving", "AUTOMOBILE", "DriveTime", ["Driving: Oneway", "Driving: Not Allowed"],
                "esriNFSBAtDeadEndsAndIntersections"),
    travel_mode("Walking", "WALK", "WalkTime", ["Walking: Not Allowed"], "esriNFSBAllowBacktrack"),
    travel_mode("Cycling", "OTHER", "BikeTime", ["Cycling: Oneway", "Cycling: Not Allowed"],
                "esriNFSBAtDeadEndsAndIntersections"),
]


def build(base, source="roads"):
    """Return the routing template XML for a base template string."""
    attrs, assigns = [], []
    i = 2
    for name, field in COSTS:
        attrs.append(attr(i, name, "Minutes", "esriNADTDouble", "esriNAUTCost", False))
        i += 1
        for elem in ("esriNETJunction", "esriNETEdge", "esriNETTurn"):
            assigns.append(default_assign(name, "xs:double", 0, elem))
        for d in ("esriNEDAlongDigitized", "esriNEDAgainstDigitized"):
            assigns.append(source_assign(name, d, "v(%s)" % field, PRELOGIC, source))
    for name, along, against in RESTR:
        attrs.append(attr(i, name, "Unknown", "esriNADTBoolean", "esriNAUTRestriction", True))
        i += 1
        for elem in ("esriNETJunction", "esriNETEdge", "esriNETTurn"):
            assigns.append(default_assign(name, "xs:boolean", "false", elem))
        assigns.append(source_assign(name, "esriNEDAlongDigitized", along, source=source))
        assigns.append(source_assign(name, "esriNEDAgainstDigitized", against, source=source))
    tm = [prop("TravelModeCount", "xs:int", len(MODES))]
    tm += [prop("TravelMode%d" % k, "xs:string", m) for k, m in enumerate(MODES)]
    tm.append(prop("DefaultTravelModeName", "xs:string", "Driving"))
    props = ("<Properties xsi:type='typens:PropertySet'><PropertyArray xsi:type='typens:ArrayOfPropertySetProperty'>"
             "<PropertySetProperty xsi:type='typens:PropertySetProperty'><Key>NetworkTravelModes</Key>"
             "<Value xsi:type='typens:PropertySet'><PropertyArray xsi:type='typens:ArrayOfPropertySetProperty'>%s"
             "</PropertyArray></Value></PropertySetProperty></PropertyArray></Properties>" % "".join(tm))

    def swap(s, old, new):
        if s.count(old) != 1:
            raise ValueError("unexpected template layout (anchor not found exactly once): " + old)
        return s.replace(old, new)

    out = swap(base, "</SupportsTurns><Properties xsi:nil='true'/>", "</SupportsTurns>" + props)
    out = swap(out, "</EvaluatedNetworkAttributes>", "".join(attrs) + "</EvaluatedNetworkAttributes>")
    out = swap(out, "</NetworkAssignments>", "".join(assigns) + "</NetworkAssignments>")
    return out


def build_file(base_xml, out_xml, source="roads"):
    with open(base_xml, encoding="utf-8-sig") as f:
        base = f.read()
    xml = build(base, source)
    with open(out_xml, "w", encoding="utf-8", newline="") as f:
        f.write(xml)
    return out_xml
