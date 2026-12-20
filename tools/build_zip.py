"""Build the downloadable toolbox ZIP.

    python tools/build_zip.py [out_dir]

Writes <out_dir>/osm2network-arcgis-pro-<version>.zip (default out_dir: dist).
The ZIP holds one folder with the toolbox, its Python package and the docs;
unzip it anywhere and add OSM2Network.pyt to ArcGIS Pro. The OSM2Network*.pyt.xml
files next to the toolbox hold the tool help. Standard library only.
"""
import glob
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["OSM2Network.pyt", "README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "LICENSE", "NOTICE"]
DIRS = ["osm2network", "docs", "examples"]
SKIP_DIRS = {"__pycache__"}
SKIP_EXT = {".pyc", ".xml"}  # .pyt.xml side files written by ArcGIS Pro inside the folders


def version():
    with open(os.path.join(ROOT, "osm2network", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__ = "([^"]+)"', f.read()).group(1)


def members():
    """Relative paths that go into the ZIP, sorted."""
    out = [f for f in FILES if os.path.exists(os.path.join(ROOT, f))]
    # tool help shown in ArcGIS Pro, written by tools/build_help.py
    out += [os.path.basename(f) for f in glob.glob(os.path.join(ROOT, "OSM2Network*.pyt.xml"))]
    for d in DIRS:
        for root, dirs, files in os.walk(os.path.join(ROOT, d)):
            dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
            for f in files:
                if os.path.splitext(f)[1] not in SKIP_EXT:
                    out.append(os.path.relpath(os.path.join(root, f), ROOT).replace(os.sep, "/"))
    return sorted(out)


def build(out_dir="dist"):
    name = "osm2network-arcgis-pro-%s" % version()
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name + ".zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in members():
            info = zipfile.ZipInfo(name + "/" + rel, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(os.path.join(ROOT, rel), "rb") as f:
                z.writestr(info, f.read())
    return path


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "dist"))
