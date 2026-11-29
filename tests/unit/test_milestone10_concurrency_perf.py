# -*- coding: utf-8 -*-
"""Milestone 10 (C2-05) deterministic tests: concurrency isolation, DoH TTL, ThreadPool caps & perf."""

import ast
import base64
import datetime
import pathlib
import sys
import threading
import time
import types
import urllib.parse


def test_resolverdns_ttl_uses_current_time_and_reraises_after_flush(monkeypatch):
    """resolverdns must expire cached entries after 1h wall-clock and reraise ConnectionError after DNS flush."""
    from core import db, resolverdns
    from platformcode import config

    domain = "cdn-ttl-test.example.com"
    real_now = datetime.datetime.now()
    fake_now = [real_now]

    class _FakeDatetimeType:
        @staticmethod
        def now(tz=None):
            return fake_now[0]

    fake_dt_mod = types.SimpleNamespace(
        datetime=_FakeDatetimeType,
        timedelta=datetime.timedelta,
    )
    monkeypatch.setattr(resolverdns, "datetime", fake_dt_mod)
    resolverdns.write_to_cache(domain, "1.1.1.1")

    # Advance clock by 2 hours after module import -> cache MUST expire and query DoH again
    fake_now[0] = real_now + datetime.timedelta(hours=2)
    doh_calls = []

    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: (
            "cloudflare" if name == "resolver_dns_provider" else default
        ),
    )
    monkeypatch.setattr(
        resolverdns.doh,
        "query",
        lambda d, **kw: doh_calls.append(d) or ["9.9.9.9"],
    )

    resolved_ip = resolverdns._resolve(domain)
    assert doh_calls == [domain], "DoH cache failed to expire after 2h (current_date frozen at import time)"
    assert resolved_ip == "9.9.9.9"
    resolverdns.flush(domain)
    db.close()

    # CipherSuiteAdapter.send() must re-raise ConnectionError after DNS flush instead of returning None
    adapter = resolverdns.CipherSuiteAdapter(domain=domain, override_dns=False)
    monkeypatch.setattr(adapter, "flushDns", lambda d, **kw: None)

    def _always_fail(self, request, **kwargs):
        raise resolverdns.requests.exceptions.ConnectionError("upstream reset")

    monkeypatch.setattr(resolverdns.HTTPAdapter, "send", _always_fail)

    req = resolverdns.requests.Request("GET", f"https://{domain}/video").prepare()
    try:
        res = adapter.send(req)
        raise AssertionError(f"Expected ConnectionError, got {res!r}")
    except resolverdns.requests.exceptions.ConnectionError:
        pass


def test_check_video_link_concurrent_does_not_corrupt_global_timeout(monkeypatch):
    """check_video_link must scope timeout per-thread without mutating HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT."""
    from core import httptools, servertools
    from core.item import Item

    orig_timeout = httptools.HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT
    seen_global = []
    seen_normalized = []
    barrier = threading.Barrier(4)

    fake_srv = types.ModuleType("servers.fake_m10_srv")

    def _test_video_exists(page_url):
        barrier.wait(timeout=2.0)
        seen_global.append(httptools.HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT)
        seen_normalized.append(httptools._normalize_timeout(None))
        return True, ""

    fake_srv.test_video_exists = _test_video_exists
    monkeypatch.setitem(sys.modules, "servers.fake_m10_srv", fake_srv)

    results = []
    errors = []

    def _worker():
        try:
            it = Item(server="fake_m10_srv", url="https://example.com/v")
            results.append(servertools.check_video_link(it, timeout=2))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    assert errors == [], f"Worker raised: {errors}"
    assert len(results) == 4
    assert httptools.HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT == orig_timeout
    assert all(val == orig_timeout for val in seen_global), (
        f"Global HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT was mutated concurrently: {seen_global}"
    )
    assert all(val == (2, 2) for val in seen_normalized), (
        f"Scoped worker timeout not applied: {seen_normalized}"
    )


def test_tmdb_thread_local_otmdb_and_capped_executor():
    """core/tmdb.py must cap _EXECUTOR <= 8 and isolate otmdb_global per thread."""
    from core import tmdb

    assert tmdb._EXECUTOR._max_workers <= 8, (
        f"tmdb._EXECUTOR max_workers exceeds 8: {tmdb._EXECUTOR._max_workers}"
    )

    seen_in_worker = []

    def _worker():
        seen_in_worker.append(tmdb._get_otmdb_global())
        tmdb._set_otmdb_global("worker_sentinel")

    tmdb._set_otmdb_global("main_sentinel")
    th = threading.Thread(target=_worker)
    th.start()
    th.join(timeout=2.0)

    assert seen_in_worker == [None], f"Thread leaked main otmdb_global: {seen_in_worker}"
    assert tmdb._get_otmdb_global() == "main_sentinel"
    tmdb._set_otmdb_global(None)


def test_all_core_and_specials_threadpoolexecutors_have_explicit_max_workers_cap():
    """Every ThreadPoolExecutor() in core/ and specials/ must specify max_workers explicitly."""
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    uncapped = []

    for folder in ("core", "specials"):
        for path in sorted((repo_root / folder).glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                is_tpe = (
                    (isinstance(func, ast.Attribute) and func.attr == "ThreadPoolExecutor")
                    or (isinstance(func, ast.Name) and func.id == "ThreadPoolExecutor")
                )
                if not is_tpe:
                    continue
                has_max = bool(node.args) or any(kw.arg == "max_workers" for kw in node.keywords)
                if not has_max:
                    uncapped.append(f"{path.relative_to(repo_root)}:{node.lineno}")

    assert uncapped == [], f"Uncapped ThreadPoolExecutor() calls found: {uncapped}"


def test_item_tourl_compact_roundtrip_and_vtt_regex_linear():
    """Item.tourl() must emit compact JSON without indentation, and support.vttToSrt() must run in linear time."""
    from core import support
    from core.item import Item

    item = Item(
        channel="testch",
        action="findvideos",
        title="Sample Title",
        url="https://example.com/item",
        infoLabels={"title": "Sample Title", "year": 2024, "tmdb_id": "999"},
    )
    encoded = item.tourl()
    raw_json = base64.b64decode(urllib.parse.unquote(encoded)).decode("utf-8")
    assert "\n" not in raw_json, "Item.tourl() emitted indented multiline JSON"
    assert "    " not in raw_json

    restored = Item().fromurl(encoded)
    assert restored.title == "Sample Title"
    assert restored.infoLabels["year"] == 2024

    # Adversarial VTT cue line that triggers catastrophic backtracking on nested quantifier
    evil_vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000 " + ("a:a:" * 19) + "!\nHello world\n"
    t0 = time.perf_counter()
    srt = support.vttToSrt(evil_vtt)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.2, f"vttToSrt took {elapsed:.2f}s (ReDoS backtracking)"
    assert "00:00:01,000 --> 00:00:02,000" in srt
    assert "Hello world" in srt
