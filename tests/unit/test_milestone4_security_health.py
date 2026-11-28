# -*- coding: utf-8 -*-
"""Milestone 4 unit & contract tests: security hardening, log scrubbing, and health-check CLI."""

import ast
import io
import json
import types

import pytest

from core import filetools, httptools
from platformcode import logger


def _read_repo_file(rel_path):
    with open(rel_path, encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------------------
# 1. Elimination of eval() / exec() in hardened modules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel_path",
    [
        "core/downloader.py",
        "core/scraper.py",
        "core/videolibrarytools.py",
        "specials/news.py",
        "specials/videolibrary.py",
        "specials/tvmoviedb.py",
        "servers/userload.py",
        "servers/zippyshare.py",
    ],
)
def test_no_eval_or_exec_calls_in_hardened_modules(rel_path):
    tree = ast.parse(_read_repo_file(rel_path), filename=rel_path)
    dangerous = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("eval", "exec"):
                dangerous.append((node.lineno, node.func.id))
    assert dangerous == [], f"{rel_path} still contains eval/exec: {dangerous}"


def test_downloader_get_download_info_safe_json_legacy_and_rejects_rce(tmp_path):
    from core.downloader import Downloader

    # Build a minimal uninitialized Downloader instance for __get_download_info__
    dl = object.__new__(Downloader)
    dl.states = types.SimpleNamespace(stopped=0, completed=3)
    dl._resume = True
    dl._seekable = True
    dl._file_size = 100
    dl._part_size = 100

    def _run_with_payload(payload_bytes):
        blob = payload_bytes + ("%016d" % 0).encode("ascii")
        dl.file = io.BytesIO(blob)
        dl.__get_download_info__()
        return dl._download_info

    # 1) Valid JSON (Python 3 writer)
    info_json = _run_with_payload(
        json.dumps({"size": 100, "parts": [{"start": 0, "end": 99, "current": 50, "status": 0}]}).encode("utf-8")
    )
    assert info_json["size"] == 100
    assert info_json["parts"][0]["current"] == 50

    # 2) Valid legacy Python dict repr
    info_legacy = _run_with_payload(
        repr({"size": 100, "parts": [{"start": 0, "end": 99, "current": 25, "status": 0}]}).encode("utf-8")
    )
    assert info_legacy["parts"][0]["current"] == 25

    # 3) Malicious eval payload must NOT execute and must reset safely
    marker = tmp_path / "pwned.txt"
    evil = f"__import__('pathlib').Path({str(marker)!r}).write_text('pwn')"
    info_evil = _run_with_payload(evil.encode("utf-8"))
    assert not marker.exists()
    assert info_evil["size"] == 100
    assert info_evil["parts"][0]["current"] == 0


def test_safe_import_validates_module_name_and_blocks_injection():
    from core import scrapertools

    mod = scrapertools.safe_import("core", "item")
    assert hasattr(mod, "Item")

    for bad_name in ("os; import sys", "../os", "a.b", "altadefinizione01()", ""):
        with pytest.raises(ValueError, match="E_PATH_INVALID"):
            scrapertools.safe_import("channels", bad_name)


def test_tvmoviedb_parse_mal_items_safe_without_eval():
    from specials import tvmoviedb

    raw_attr = "[{&quot;anime_title&quot;:&quot;Test&quot;,&quot;num_watched_episodes&quot;:1,&quot;anime_num_episodes&quot;:12,&quot;anime_airing_status&quot;:2,&quot;anime_media_type_string&quot;:&quot;TV&quot;,&quot;anime_image_path&quot;:&quot;/img.jpg&quot;,&quot;anime_url&quot;:&quot;/anime/1&quot;,&quot;score&quot;:8,&quot;extra&quot;:null,&quot;flag&quot;:true}]"
    parsed = tvmoviedb._parse_mal_items(raw_attr)
    assert isinstance(parsed, list) and len(parsed) == 1
    assert parsed[0]["anime_title"] == "Test"
    assert parsed[0]["extra"] is None
    assert parsed[0]["flag"] is True

    with pytest.raises(ValueError):
        tvmoviedb._parse_mal_items("__import__('os').system('echo x')")


def test_zippyshare_safe_eval_arith_allows_math_and_blocks_code():
    from servers import zippyshare

    assert zippyshare._safe_eval_arith("10 % 3 + 4 * 2") == 9
    assert zippyshare._safe_eval_arith("(100 + 20) // 6") == 20

    with pytest.raises(ValueError):
        zippyshare._safe_eval_arith("__import__('os').system('echo pwn')")


# ---------------------------------------------------------------------------
# 2. TLS warning suppression & Log / Header sanitization
# ---------------------------------------------------------------------------


def test_httptools_does_not_globally_disable_tls_warnings():
    src = _read_repo_file("core/httptools.py")
    assert "urllib3.disable_warnings" not in src


def test_httptools_fill_fields_post_redacts_cookies_and_sensitive_headers():
    fake_req = types.SimpleNamespace(
        cookies={"sessionid": "SUPER_SECRET_COOKIE"},
        encoding="utf-8",
    )
    response = {
        "code": 200,
        "data": "ok",
        "headers": {
            "Content-Type": "text/html",
            "Set-Cookie": "auth=SECRET_SET_COOKIE; HttpOnly",
        },
    }
    req_headers = {
        "User-Agent": "S4Me-Test",
        "Authorization": "Bearer TOP_SECRET_JWT",
        "Cookie": "cf_clearance=SECRET_CF",
        "Px-Token": "SECRET_PX_TOKEN",
        "X-Api-Key": "SECRET_API_KEY",
    }

    info_dict, _ = httptools.fill_fields_post([], fake_req, response, req_headers, inicio=0.0)
    rendered = "\n".join(f"{k}: {v}" for k, v in info_dict)

    for secret in (
        "SUPER_SECRET_COOKIE",
        "SECRET_SET_COOKIE",
        "TOP_SECRET_JWT",
        "SECRET_CF",
        "SECRET_PX_TOKEN",
        "SECRET_API_KEY",
    ):
        assert secret not in rendered
    assert "[REDACTED]" in rendered
    assert "S4Me-Test" in rendered


def test_logger_sanitize_log_text_scrubs_tokens_and_cookies():
    raw_log = (
        "2026-11-28 INFO: Starting addon\n"
        "DEBUG: - Authorization: Bearer my_secret_jwt_123\n"
        "DEBUG: - Cookie: session=abc987; cf_clearance=xyz\n"
        "DEBUG: - Set-Cookie: token=secret_cookie; Path=/\n"
        "DEBUG: - Px-Token: c48912u84u0238u82\n"
        "DEBUG: url=https://example.com?api_key=MYAPIKEY99&token=TOK123\n"
    )
    cleaned = logger.sanitize_log_text(raw_log)
    for secret in ("my_secret_jwt_123", "abc987", "secret_cookie", "c48912u84u0238u82", "MYAPIKEY99", "TOK123"):
        assert secret not in cleaned
    assert "Starting addon" in cleaned
    assert "[REDACTED]" in cleaned


# ---------------------------------------------------------------------------
# 3. Path traversal hardening
# ---------------------------------------------------------------------------


def test_filetools_validate_path_strips_dotdot_segments():
    assert ".." not in filetools.validate_path("special://profile/../../etc/passwd")
    assert ".." not in filetools.validate_path("downloads/../../secret.txt")


def test_downloads_safe_path_blocks_traversal_in_loaded_item():
    from specials import downloads

    with pytest.raises(ValueError, match="E_PATH_INVALID"):
        downloads._safe_download_path("../../outside.mkv")


# ---------------------------------------------------------------------------
# 4. Headless Health-Check CLI & channels.json integrity
# ---------------------------------------------------------------------------


def test_health_check_cli_generates_json_and_markdown_reports_offline(tmp_path):
    from tools import health_check

    json_out = tmp_path / "health.json"
    md_out = tmp_path / "health.md"

    rc = health_check.main(["--json-out", str(json_out), "--md-out", str(md_out)])
    assert rc in (0, 1)
    assert json_out.is_file()
    assert md_out.is_file()

    report = json.loads(json_out.read_text(encoding="utf-8"))
    assert report["channels_json"]["valid"] is True
    assert report["channels"]["total_modules"] >= 50
    assert report["servers"]["total_modules"] >= 100
    assert isinstance(report["degraded"]["channels"], list)
    assert isinstance(report["degraded"]["servers"], list)
    # Known broken server modules in repo should be flagged cleanly without crashing the CLI
    degraded_server_ids = {entry["id"] for entry in report["degraded"]["servers"]}
    assert "clicknupload" in degraded_server_ids or "gamovideo" in degraded_server_ids

    md_text = md_out.read_text(encoding="utf-8")
    assert "Health Check" in md_text
    assert "channels.json" in md_text
