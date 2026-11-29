# -*- coding: utf-8 -*-
"""Milestone 5 release packaging & addon.xml verification tests."""

import os
import sys
import xml.etree.ElementTree as ET
import zipfile

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools import build_release


def test_addon_xml_requires_python3_and_optional_web_pdb():
    addon_id, version = build_release.validate_addon_metadata(REPO_ROOT)
    assert addon_id == "plugin.video.s4me"
    assert version

    tree = ET.parse(os.path.join(REPO_ROOT, "addon.xml"))
    root = tree.getroot()
    imports = {
        imp.attrib.get("addon"): imp.attrib
        for imp in root.findall("./requires/import")
    }
    assert "xbmc.python" in imports
    assert imports["xbmc.python"].get("version") == "3.0.0"
    assert imports.get("script.module.web-pdb", {}).get("optional") == "true"


def test_build_release_zip_includes_only_runtime_and_license(tmp_path):
    res = build_release.build_release_zip(repo_root=REPO_ROOT, out_dir=str(tmp_path))
    zip_path = res["zip_path"]
    assert os.path.isfile(zip_path)

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()

    assert "plugin.video.s4me/addon.xml" in names
    assert "plugin.video.s4me/LICENSE" in names
    assert "plugin.video.s4me/default.py" in names
    assert "plugin.video.s4me/service.py" in names
    assert "plugin.video.s4me/tools/UserAgent.csv" in names

    forbidden_segments = (
        "/.git/",
        "/.github/",
        "/.agent/",
        "/docs/",
        "/tests/",
        "/__pycache__/",
        "/.pytest_cache/",
        "/.ruff_cache/",
    )
    forbidden_basenames = {"AGENTS.md", "GEMINI.md", ".gitignore", "README.md", "CONTRIBUTING.md"}

    for name in names:
        assert name.startswith("plugin.video.s4me/"), f"Unexpected archive root in {name}"
        for seg in forbidden_segments:
            assert seg not in name, f"Forbidden directory in zip: {name}"
        if "/tools/" in name:
            assert name == "plugin.video.s4me/tools/UserAgent.csv", f"Dev tool leaked into zip: {name}"
        assert not name.endswith(".pyc"), f"Compiled python file leaked into zip: {name}"
        assert os.path.basename(name) not in forbidden_basenames, f"Forbidden file in zip: {name}"
