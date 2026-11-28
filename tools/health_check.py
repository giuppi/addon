# -*- coding: utf-8 -*-
"""Headless health-check CLI for channels.json, channels/, and servers/.

Validates JSON integrity, metadata schemas (CONTRACTS.md Sections 3 & 4),
clean module imports in a Kodi-stubbed offline environment, and outputs
JSON and Markdown diagnostic reports of degraded modules.
"""

import argparse
import importlib
import json
import os
import shutil
import socket
import sys
import tempfile
from contextlib import contextmanager


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIB_DIR = os.path.join(REPO_ROOT, "lib")


class _OfflineNetworkBlocked(RuntimeError):
    """Raised when a module attempts outbound network I/O during offline import."""


@contextmanager
def _block_outbound_network(enabled=True):
    if not enabled:
        yield
        return

    orig_create_conn = socket.create_connection
    orig_getaddrinfo = socket.getaddrinfo

    def _blocked(*args, **kwargs):
        raise _OfflineNetworkBlocked("E_OFFLINE_NETWORK_BLOCKED: network I/O at import time")

    socket.create_connection = _blocked
    socket.getaddrinfo = _blocked
    try:
        yield
    finally:
        socket.create_connection = orig_create_conn
        socket.getaddrinfo = orig_getaddrinfo


def _setup_headless_env(repo_root):
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    lib_dir = os.path.join(repo_root, "lib")
    if os.path.isdir(lib_dir) and lib_dir not in sys.path:
        sys.path.append(lib_dir)

    tmp_dir = tempfile.mkdtemp(prefix="s4me_health_")
    from tests.stubs.kodi_stubs import install_kodi_stubs

    install_kodi_stubs(repo_root=repo_root, base_tmp_dir=tmp_dir)
    return tmp_dir


def validate_channels_json(path):
    """Validate root channels.json structure and URL values."""
    errors = []
    domains = set()
    data = {}
    if not os.path.isfile(path):
        return {"valid": False, "errors": ["Missing channels.json"], "direct_count": 0, "findhost_count": 0, "ids": set()}

    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:
        return {"valid": False, "errors": [f"Invalid JSON: {exc}"], "direct_count": 0, "findhost_count": 0, "ids": set()}

    if not isinstance(data, dict):
        return {"valid": False, "errors": ["Top-level JSON must be an object"], "direct_count": 0, "findhost_count": 0, "ids": set()}

    for section in ("direct", "findhost"):
        sec_val = data.get(section)
        if not isinstance(sec_val, dict):
            errors.append(f"Missing or non-dict section '{section}'")
            continue
        for ch_id, url in sec_val.items():
            domains.add(ch_id)
            if not isinstance(url, str) or not (url.startswith("http://") or url.startswith("https://")):
                errors.append(f"{section}.{ch_id}: invalid URL {url!r}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "direct_count": len(data.get("direct", {})) if isinstance(data.get("direct"), dict) else 0,
        "findhost_count": len(data.get("findhost", {})) if isinstance(data.get("findhost"), dict) else 0,
        "ids": domains,
    }


def _validate_metadata(kind, mod_id, json_path):
    required = {
        "channel": (("id", str), ("name", str), ("active", bool), ("language", list), ("categories", list)),
        "server": (("id", str), ("name", str), ("active", bool), ("free", bool)),
    }[kind]
    try:
        with open(json_path, encoding="utf-8") as fh:
            meta = json.load(fh)
    except Exception as exc:
        return None, ("invalid_json", f"Invalid JSON: {exc}")

    if not isinstance(meta, dict):
        return None, ("schema_error", "Metadata JSON must be an object")

    for field, expected_type in required:
        if field not in meta or not isinstance(meta[field], expected_type):
            return meta, ("schema_error", f"Missing or invalid field '{field}' (expected {expected_type.__name__})")

    if meta.get("id") != mod_id:
        return meta, ("schema_error", f"Metadata id {meta.get('id')!r} != filename {mod_id!r}")

    if kind == "server":
        fv = meta.get("find_videos")
        if not isinstance(fv, dict) or not isinstance(fv.get("patterns"), list):
            return meta, ("schema_error", "Missing or invalid 'find_videos.patterns' list")

    return meta, None


def _classify_import_exception(exc):
    msg = f"{type(exc).__name__}: {exc}"
    if isinstance(exc, _OfflineNetworkBlocked) or "E_OFFLINE_NETWORK_BLOCKED" in msg or "ReadTimeout" in msg:
        return "network_at_import", msg
    if isinstance(exc, SyntaxError):
        return "syntax_error", msg
    if isinstance(exc, KeyError):
        return "missing_domain", msg
    return "import_error", msg


def _scan_modules(repo_root, kind, allow_network=False):
    pkg = "channels" if kind == "channel" else "servers"
    folder = os.path.join(repo_root, pkg)
    entries = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    py_ids = {f[:-3] for f in entries if f.endswith(".py") and f != "__init__.py"}
    json_ids = {f[:-5] for f in entries if f.endswith(".json")}
    all_ids = sorted(py_ids | json_ids)

    degraded = []
    healthy = 0
    active_count = 0
    entrypoint = "mainlist" if kind == "channel" else "get_video_url"

    for mod_id in all_ids:
        has_py = mod_id in py_ids
        has_json = mod_id in json_ids
        meta = None
        is_active = True

        if has_json:
            meta, meta_err = _validate_metadata(kind, mod_id, os.path.join(folder, f"{mod_id}.json"))
            if isinstance(meta, dict) and isinstance(meta.get("active"), bool):
                is_active = meta["active"]
            if meta_err:
                degraded.append({"id": mod_id, "active": is_active, "category": meta_err[0], "detail": meta_err[1]})
                continue
        else:
            degraded.append({"id": mod_id, "active": is_active, "category": "orphan_file", "detail": "Missing .json metadata"})
            continue

        if is_active:
            active_count += 1

        if not has_py:
            degraded.append({"id": mod_id, "active": is_active, "category": "orphan_file", "detail": "Missing .py implementation"})
            continue

        try:
            with _block_outbound_network(enabled=not allow_network):
                mod = importlib.import_module(f"{pkg}.{mod_id}")
        except BaseException as exc:
            cat, detail = _classify_import_exception(exc)
            degraded.append({"id": mod_id, "active": is_active, "category": cat, "detail": detail})
            continue

        if is_active and not callable(getattr(mod, entrypoint, None)):
            degraded.append(
                {
                    "id": mod_id,
                    "active": is_active,
                    "category": "missing_entrypoint",
                    "detail": f"Missing callable '{entrypoint}'",
                }
            )
            continue

        healthy += 1

    return {
        "total_modules": len(all_ids),
        "py_files": len(py_ids),
        "json_files": len(json_ids),
        "active": active_count,
        "healthy": healthy,
        "degraded_count": len(degraded),
    }, degraded


def run_health_check(repo_root=REPO_ROOT, allow_network=False):
    """Run offline health-check on channels.json, channels/, and servers/."""
    tmp_dir = _setup_headless_env(repo_root)
    try:
        cj_res = validate_channels_json(os.path.join(repo_root, "channels.json"))
        ch_summary, ch_degraded = _scan_modules(repo_root, "channel", allow_network=allow_network)
        sv_summary, sv_degraded = _scan_modules(repo_root, "server", allow_network=allow_network)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return {
        "channels_json": {
            "valid": cj_res["valid"],
            "errors": cj_res["errors"],
            "direct_count": cj_res["direct_count"],
            "findhost_count": cj_res["findhost_count"],
        },
        "channels": ch_summary,
        "servers": sv_summary,
        "degraded": {
            "channels": ch_degraded,
            "servers": sv_degraded,
        },
    }


def render_markdown(report):
    """Render a compact Markdown diagnostic summary from a health-check report."""
    cj = report["channels_json"]
    ch = report["channels"]
    sv = report["servers"]
    lines = [
        "# Stream4Me Headless Health Check Report",
        "",
        "## Summary",
        f"- **channels.json**: {'VALID' if cj['valid'] else 'INVALID'} "
        f"(direct={cj['direct_count']}, findhost={cj['findhost_count']}, errors={len(cj['errors'])})",
        f"- **channels/**: {ch['healthy']}/{ch['total_modules']} healthy "
        f"(active={ch['active']}, degraded={ch['degraded_count']})",
        f"- **servers/**: {sv['healthy']}/{sv['total_modules']} healthy "
        f"(active={sv['active']}, degraded={sv['degraded_count']})",
        "",
    ]

    if cj["errors"]:
        lines.append("## channels.json Errors")
        for err in cj["errors"]:
            lines.append(f"- {err}")
        lines.append("")

    for section, title in (("channels", "Degraded Channels"), ("servers", "Degraded Servers")):
        items = report["degraded"][section]
        lines.append(f"## {title} ({len(items)})")
        if not items:
            lines.append("- None")
        else:
            lines.append("| ID | Active | Category | Detail |")
            lines.append("| :--- | :--- | :--- | :--- |")
            for item in items:
                detail = str(item["detail"]).replace("|", "\\|").replace("\n", " ")[:140]
                lines.append(f"| `{item['id']}` | `{item['active']}` | `{item['category']}` | {detail} |")
        lines.append("")

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Headless health-check for Stream4Me channels and servers.")
    parser.add_argument("--repo-root", default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--json-out", help="Write JSON report to file")
    parser.add_argument("--md-out", help="Write Markdown report to file")
    parser.add_argument("--allow-network", action="store_true", help="Allow network I/O during module imports")
    parser.add_argument("--strict", action="store_true", help="Exit 1 if any active channel/server is degraded")
    args = parser.parse_args(argv)

    report = run_health_check(repo_root=os.path.abspath(args.repo_root), allow_network=args.allow_network)

    if args.json_out:
        out_dir = os.path.dirname(os.path.abspath(args.json_out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)

    md_text = render_markdown(report)
    if args.md_out:
        out_dir = os.path.dirname(os.path.abspath(args.md_out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.md_out, "w", encoding="utf-8") as fh:
            fh.write(md_text)

    ch = report["channels"]
    sv = report["servers"]
    print(
        f"channels.json={'VALID' if report['channels_json']['valid'] else 'INVALID'} | "
        f"channels={ch['healthy']}/{ch['total_modules']} (degraded={ch['degraded_count']}) | "
        f"servers={sv['healthy']}/{sv['total_modules']} (degraded={sv['degraded_count']})"
    )

    if not report["channels_json"]["valid"]:
        return 1
    if args.strict:
        active_degraded = [
            x for x in (report["degraded"]["channels"] + report["degraded"]["servers"]) if x.get("active")
        ]
        if active_degraded:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
