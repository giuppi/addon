# -*- coding: utf-8 -*-
"""Unit tests for headless Kodi stubs and core/httptools anti-freeze protections."""

import os
import reprlib
import time

import pytest
from lib import requests
from lib.requests.adapters import BaseAdapter

from core import httptools


class _FakeAdapter(BaseAdapter):
    """In-memory requests adapter returning scripted responses or raising exceptions."""

    def __init__(self, handler):
        super().__init__()
        self.handler = handler
        self.calls = []

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        self.calls.append(
            {
                "method": request.method,
                "url": request.url,
                "timeout": timeout,
                "headers": dict(request.headers),
            }
        )
        result = self.handler(request, timeout, len(self.calls))
        if isinstance(result, BaseException):
            raise result
        resp = requests.Response()
        resp.status_code = result.get("status", 200)
        resp.url = result.get("url", request.url)
        resp._content = result.get("body", b"")
        resp.headers.update(result.get("headers", {}))
        resp.request = request
        return resp

    def close(self):
        pass


def _make_session_factory(adapter):
    def _factory():
        s = requests.Session()
        s.mount("https://", adapter)
        s.mount("http://", adapter)
        return s

    return _factory


def test_kodi_stubs_and_stdlib_reprlib_not_shadowed():
    import xbmc
    import xbmcaddon
    import xbmcgui
    import xbmcplugin
    import xbmcvfs

    repo_lib_dir = os.path.normcase(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "lib")))
    reprlib_path = os.path.normcase(os.path.abspath(reprlib.__file__))
    assert not reprlib_path.startswith(repo_lib_dir + os.sep)
    assert xbmc.Monitor().abortRequested() is False
    assert xbmcaddon.Addon("plugin.video.s4me").getAddonInfo("id") == "plugin.video.s4me"
    prog = xbmcgui.DialogProgress()
    prog.create("Title")
    prog.close()
    assert prog.closed is True
    assert hasattr(xbmcplugin, "endOfDirectory")
    assert xbmcvfs.translatePath("special://temp/x").endswith("x")


def test_timeout_zero_or_none_never_passes_infinite_timeout(monkeypatch):
    adapter = _FakeAdapter(lambda req, timeout, n: {"status": 200, "body": b"ok"})
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))
    monkeypatch.setattr(httptools, "HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT", 0)

    resp = httptools.downloadpage("https://example.com/a", timeout=0, use_requests=True, alfa_s=True)
    assert resp.success is True
    assert len(adapter.calls) == 1
    sent_timeout = adapter.calls[0]["timeout"]
    assert isinstance(sent_timeout, tuple) and len(sent_timeout) == 2
    assert sent_timeout[0] >= 1 and sent_timeout[1] >= 1

    resp2 = httptools.downloadpage("https://example.com/b", timeout=None, use_requests=True, alfa_s=True)
    assert resp2.success is True
    sent_timeout2 = adapter.calls[1]["timeout"]
    assert isinstance(sent_timeout2, tuple) and len(sent_timeout2) == 2
    assert sent_timeout2[0] >= 1 and sent_timeout2[1] >= 1

    resp3 = httptools.downloadpage("https://example.com/c", timeout=12, use_requests=True, alfa_s=True)
    assert resp3.success is True
    assert adapter.calls[2]["timeout"] == (5, 12)


def test_hang_timeout_exception_returns_clean_error_response(monkeypatch):
    def _timeout_handler(req, timeout, n):
        raise requests.exceptions.ReadTimeout("timed out")

    adapter = _FakeAdapter(_timeout_handler)
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    resp = httptools.downloadpage("https://slow.example.com/item", timeout=(1, 2), use_requests=True, alfa_s=True)
    assert resp.success is False
    assert resp.code == 0
    assert resp.data == ""
    assert resp.json == {}
    assert adapter.calls[0]["timeout"] == (1, 2)


def test_get_redirect_loop_capped_by_max_redirects(monkeypatch):
    def _loop_handler(req, timeout, n):
        return {
            "status": 302,
            "headers": {"Location": "https://loop.example.com/step"},
            "body": b"",
        }

    adapter = _FakeAdapter(_loop_handler)
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    resp = httptools.downloadpage("https://loop.example.com/step", use_requests=True, alfa_s=True)
    assert resp.success is False
    assert resp.code == 0
    # Default max_redirects=5 => at most 6 HTTP attempts (1 initial + 5 redirects), never 30+
    assert len(adapter.calls) <= 6


def test_post_redirect_loop_aborts_and_fails_cleanly(monkeypatch):
    def _post_loop_handler(req, timeout, n):
        return {
            "status": 301,
            "headers": {"Location": "https://postloop.example.com/submit"},
            "body": b"",
        }

    adapter = _FakeAdapter(_post_loop_handler)
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    resp = httptools.downloadpage(
        "https://postloop.example.com/submit",
        post={"k": "v"},
        max_redirects=3,
        use_requests=True,
        alfa_s=True,
    )
    assert resp.success is False
    assert resp.code == 0
    assert len(adapter.calls) <= 3


def test_circuit_breaker_opens_on_repeated_503_and_recovers_after_cooldown(monkeypatch):
    state = {"status": 503}

    def _flaky_handler(req, timeout, n):
        if "healthy.example.com" in req.url:
            return {"status": 200, "body": b"healthy"}
        return {"status": state["status"], "body": b"unavailable"}

    adapter = _FakeAdapter(_flaky_handler)
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    # 3 consecutive 503 failures trip the circuit breaker for flaky.example.com
    for _ in range(3):
        r = httptools.downloadpage(
            "https://flaky.example.com/page",
            cb_cooldown=0.05,
            use_requests=True,
            alfa_s=True,
        )
        assert r.success is False
        assert r.code == 503

    calls_after_trip = len(adapter.calls)
    assert calls_after_trip == 3

    # 4th call must short-circuit immediately without hitting the network
    r_open = httptools.downloadpage(
        "https://flaky.example.com/page",
        cb_cooldown=0.05,
        use_requests=True,
        alfa_s=True,
    )
    assert r_open.success is False
    assert r_open.code == 0
    assert "E_CIRCUIT_OPEN" in getattr(r_open, "error", "")
    assert len(adapter.calls) == calls_after_trip

    # Other domains must remain unaffected
    r_other = httptools.downloadpage(
        "https://healthy.example.com/ok",
        cb_cooldown=0.05,
        use_requests=True,
        alfa_s=True,
    )
    assert r_other.success is True
    assert r_other.code == 200

    # Wait for configurable cooldown -> HALF-OPEN allows 1 probe; 200 closes circuit
    time.sleep(0.06)
    state["status"] = 200
    r_probe = httptools.downloadpage(
        "https://flaky.example.com/page",
        cb_cooldown=0.05,
        use_requests=True,
        alfa_s=True,
    )
    assert r_probe.success is True
    assert r_probe.code == 200

    r_closed = httptools.downloadpage(
        "https://flaky.example.com/page",
        cb_cooldown=0.05,
        use_requests=True,
        alfa_s=True,
    )
    assert r_closed.success is True


def test_circuit_breaker_half_open_failure_reopens_circuit(monkeypatch):
    adapter = _FakeAdapter(lambda req, timeout, n: {"status": 503, "body": b"still down"})
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    for _ in range(3):
        httptools.downloadpage("https://reopen.example.com/", cb_cooldown=0.05, use_requests=True, alfa_s=True)
    assert len(adapter.calls) == 3

    time.sleep(0.06)
    # 1 probe allowed in HALF-OPEN; 503 must immediately re-open circuit
    r_probe = httptools.downloadpage("https://reopen.example.com/", cb_cooldown=0.05, use_requests=True, alfa_s=True)
    assert r_probe.code == 503
    assert len(adapter.calls) == 4

    r_reopened = httptools.downloadpage("https://reopen.example.com/", cb_cooldown=0.05, use_requests=True, alfa_s=True)
    assert r_reopened.code == 0
    assert "E_CIRCUIT_OPEN" in r_reopened.error
    assert len(adapter.calls) == 4


def test_post_redirect_chain_exceeding_max_redirects_fails(monkeypatch):
    def _chain_handler(req, timeout, n):
        return {
            "status": 301,
            "headers": {"Location": f"https://chain.example.com/hop/{n}"},
            "body": b"",
        }

    adapter = _FakeAdapter(_chain_handler)
    monkeypatch.setattr(requests, "session", _make_session_factory(adapter))

    resp = httptools.downloadpage(
        "https://chain.example.com/start",
        post={"a": "1"},
        max_redirects=2,
        use_requests=True,
        alfa_s=True,
    )
    assert resp.success is False
    assert resp.code == 0
    assert len(adapter.calls) == 3


def test_save_cookies_releases_lock_on_error(monkeypatch):
    def _boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(httptools.cj, "save", _boom)
    with pytest.raises(OSError):
        httptools.save_cookies(alfa_s=True)

    acquired = httptools.cookies_lock.acquire(blocking=False)
    try:
        assert acquired is True
    finally:
        if acquired:
            httptools.cookies_lock.release()


def test_no_direct_http_calls_without_timeout_in_core_platformcode_specials():
    """CONTRACTS.md §2: no direct requests.* or urlopen() calls without explicit timeout=."""
    import ast
    import pathlib

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    http_methods = {"get", "post", "head", "put", "delete", "request"}
    offenders = []

    files = [
        repo_root / name
        for name in ("default.py", "service.py", "channelselector.py", "contextmenu.py")
    ]
    for folder in ("core", "platformcode", "specials"):
        files.extend(sorted((repo_root / folder).glob("*.py")))

    for path in files:
        if not path.exists():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_direct_http = False
            if isinstance(func, ast.Attribute):
                if func.attr == "urlopen":
                    is_direct_http = True
                elif (
                    func.attr in http_methods
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "requests"
                ):
                    is_direct_http = True
            elif isinstance(func, ast.Name) and func.id == "urlopen":
                is_direct_http = True

            if not is_direct_http:
                continue
            has_timeout = any(kw.arg == "timeout" for kw in node.keywords)
            if not has_timeout:
                offenders.append(f"{path.relative_to(repo_root)}:{node.lineno}")

    assert offenders == [], f"Direct HTTP calls without timeout=: {offenders}"


def test_checkhost_rqst_passes_explicit_timeout(monkeypatch):
    """platformcode/checkhost.py runs on startup via service.py and must pass timeout to requests.head."""
    from platformcode import checkhost

    seen = []

    class _FakeResp:
        status_code = 200
        url = "https://example.com"
        history = []

    def _fake_head(url, **kwargs):
        seen.append((url, kwargs))
        return _FakeResp()

    monkeypatch.setattr(checkhost.requests, "head", _fake_head)
    monkeypatch.setattr(checkhost, "get_dns_labels", lambda max_wait=3: ["1.1.1.1", "8.8.8.8"])
    checker = checkhost.Kdicc(view_msg=False)
    res = checker.rqst(["https://example.com"])

    assert len(res) == 1
    assert res[0]["code"] == 200
    assert seen and "timeout" in seen[0][1]
    assert seen[0][1]["timeout"] is not None
