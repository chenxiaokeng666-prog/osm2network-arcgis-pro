import importlib.util
import os
import zipfile

HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("build_zip", os.path.join(HERE, "..", "tools", "build_zip.py"))
build_zip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_zip)


def test_zip_has_toolbox_and_package(tmp_path):
    path = build_zip.build(str(tmp_path))
    names = zipfile.ZipFile(path).namelist()
    top = "osm2network-arcgis-pro-%s/" % build_zip.version()
    assert all(n.startswith(top) for n in names)
    rel = {n[len(top):] for n in names}
    for need in ("OSM2Network.pyt", "osm2network/__init__.py", "osm2network/arcgis_ops.py",
                 "osm2network/pbf.py", "README.md", "LICENSE", "docs/user-guide.md"):
        assert need in rel, need
    assert "OSM2Network.pyt.xml" in rel and "OSM2Network.CreateOSMNetworkDataset.pyt.xml" in rel
    assert not [n for n in rel if n.startswith("tests/") or n.endswith(".pyc")]
    assert not [n for n in rel if n.endswith(".pyt.xml") and "/" in n]


def test_zip_is_reproducible(tmp_path):
    a = open(build_zip.build(str(tmp_path / "a")), "rb").read()
    b = open(build_zip.build(str(tmp_path / "b")), "rb").read()
    assert a == b
