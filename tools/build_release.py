# -*- coding: utf-8 -*-
"""Build an installable Kodi addon ZIP containing runtime files and LICENSE only."""

import argparse
import os
import subprocess
import xml.etree.ElementTree as ET
import zipfile


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

RUNTIME_ROOT_FILES = (
    "addon.xml",
    "LICENSE",
    "__init__.py",
    "default.py",
    "service.py",
    "channelselector.py",
    "contextmenu.py",
    "channels.json",
    "default_channel_settings.json",
    "tools/UserAgent.csv",
)

RUNTIME_DIRS = (
    "channels",
    "core",
    "lib",
    "platformcode",
    "resources",
    "servers",
    "specials",
)

EXCLUDED_DIRS = frozenset({
    ".git",
    ".github",
    ".agent",
    "docs",
    "tests",
    "tools",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "reports",
    "dist",
    ".idea",
    ".vscode",
    "bin",
})

EXCLUDED_FILES = frozenset({
    "AGENTS.md",
    "GEMINI.md",
    "README.md",
    "CONTRIBUTING.md",
    ".gitignore",
    ".DS_Store",
    ".directory",
    "custom_code.json",
    "last_commit.txt",
})

EXCLUDED_EXTS = frozenset({
    ".pyc",
    ".pyo",
    ".tmp",
    ".bak",
    ".orig",
    ".rej",
    ".swp",
    ".zip",
    ".log",
})


def _parse_version_tuple(ver_str):
    parts = []
    for token in (ver_str or "").split("."):
        try:
            parts.append(int(token))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def validate_addon_metadata(repo_root):
    """Validate addon.xml structure, xbmc.python requirement, GPL-3.0 license and assets."""
    addon_xml = os.path.join(repo_root, "addon.xml")
    if not os.path.isfile(addon_xml):
        raise FileNotFoundError(f"Missing addon.xml in {repo_root}")

    tree = ET.parse(addon_xml)
    root = tree.getroot()
    addon_id = root.attrib.get("id", "").strip()
    version = root.attrib.get("version", "").strip()
    if not addon_id or not version:
        raise ValueError("addon.xml missing 'id' or 'version' attribute")

    requires = root.find("requires")
    if requires is None:
        raise ValueError("addon.xml missing <requires> block")

    py_imports = [imp for imp in requires.findall("import") if imp.attrib.get("addon") == "xbmc.python"]
    if not py_imports:
        raise ValueError("addon.xml <requires> missing <import addon='xbmc.python' .../>")
    py_ver = py_imports[0].attrib.get("version", "0.0.0")
    if _parse_version_tuple(py_ver) < (3, 0, 0):
        raise ValueError(f"xbmc.python version {py_ver!r} must be >= 3.0.0 for Kodi 19-22")

    for imp in requires.findall("import"):
        if imp.attrib.get("addon") == "script.module.web-pdb" and imp.attrib.get("optional") != "true":
            raise ValueError("script.module.web-pdb must be marked optional='true'")

    license_path = os.path.join(repo_root, "LICENSE")
    if not os.path.isfile(license_path):
        raise FileNotFoundError("Missing GPL-3.0 LICENSE file at repository root")

    lic_el = root.find("./extension[@point='xbmc.addon.metadata']/license")
    if lic_el is None or "gpl" not in (lic_el.text or "").lower():
        raise ValueError("addon.xml metadata missing GNU GPL license declaration")

    assets_el = root.find("./extension[@point='xbmc.addon.metadata']/assets")
    if assets_el is not None:
        for child in assets_el:
            rel = (child.text or "").strip()
            if rel and not os.path.isfile(os.path.join(repo_root, rel)):
                raise FileNotFoundError(f"Missing asset declared in addon.xml: {rel}")

    return addon_id, version


def collect_runtime_files(repo_root):
    """Return sorted relative POSIX paths of runtime files (and LICENSE) to package."""
    files = []

    for name in RUNTIME_ROOT_FILES:
        full = os.path.join(repo_root, name)
        if os.path.isfile(full):
            files.append(name)

    for top_dir in RUNTIME_DIRS:
        base = os.path.join(repo_root, top_dir)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIRS)
            for fname in sorted(filenames):
                if fname in EXCLUDED_FILES:
                    continue
                _, ext = os.path.splitext(fname)
                if ext.lower() in EXCLUDED_EXTS:
                    continue
                full = os.path.join(dirpath, fname)
                rel = os.path.relpath(full, repo_root).replace(os.sep, "/")
                files.append(rel)

    return sorted(set(files))


def build_release_zip(repo_root=REPO_ROOT, out_dir=None, output_path=None, dry_run=False):
    """Validate addon metadata and build an installable Kodi ZIP package."""
    addon_id, version = validate_addon_metadata(repo_root)
    rel_files = collect_runtime_files(repo_root)

    if output_path:
        zip_path = os.path.abspath(output_path)
    else:
        target_dir = os.path.abspath(out_dir or os.path.join(repo_root, "dist"))
        zip_path = os.path.join(target_dir, f"{addon_id}-{version}.zip")

    total_bytes = sum(os.path.getsize(os.path.join(repo_root, rel)) for rel in rel_files)

    if not dry_run:
        os.makedirs(os.path.dirname(zip_path), exist_ok=True)
        head_sha = None
        if "last_commit.txt" not in rel_files and os.path.isdir(os.path.join(repo_root, ".git")):
            try:
                head_sha = subprocess.check_output(
                    ["git", "-C", repo_root, "rev-parse", "HEAD"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                ).strip()
            except Exception:
                head_sha = None
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for rel in rel_files:
                zf.write(os.path.join(repo_root, rel), arcname=f"{addon_id}/{rel}")
            if head_sha:
                zf.writestr(f"{addon_id}/last_commit.txt", head_sha)

    return {
        "addon_id": addon_id,
        "version": version,
        "zip_path": zip_path,
        "file_count": len(rel_files),
        "total_bytes": total_bytes,
        "files": rel_files,
        "dry_run": dry_run,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build installable Kodi ZIP for plugin.video.s4me.")
    parser.add_argument("--repo-root", default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--out-dir", default=os.path.join(REPO_ROOT, "dist"), help="Output directory for ZIP")
    parser.add_argument("--output", help="Explicit output ZIP path (overrides --out-dir)")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list count without creating ZIP")
    args = parser.parse_args(argv)

    res = build_release_zip(
        repo_root=os.path.abspath(args.repo_root),
        out_dir=args.out_dir,
        output_path=args.output,
        dry_run=args.dry_run,
    )
    mode = "DRY-RUN" if res["dry_run"] else "BUILT"
    print(f"[{mode}] {res['addon_id']} v{res['version']} -> {res['zip_path']} ({res['file_count']} files, {res['total_bytes']} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
