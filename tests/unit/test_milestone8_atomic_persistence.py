# -*- coding: utf-8 -*-
"""Milestone 8 (C2-03) deterministic tests: atomic persistence, VFS FD hygiene & cookie I/O throttle."""

import json
import os


def test_filetools_read_closes_xbmcvfs_file(tmp_path, monkeypatch):
    """filetools.read() via xbmcvfs.File must always call close() to prevent FD leaks."""
    from core import filetools

    sample = tmp_path / "sample.txt"
    sample.write_text("line1\nline2\n", encoding="utf-8")

    closed_flags = []

    class _TrackingVfsFile:
        def __init__(self, path, mode="r"):
            self._f = open(path, mode, encoding="utf-8")
            self.closed = False

        def read(self):
            return self._f.read()

        def close(self):
            self.closed = True
            closed_flags.append(True)
            self._f.close()

    monkeypatch.setattr(filetools, "xbmc_vfs", True)
    monkeypatch.setattr(filetools.xbmcvfs, "File", _TrackingVfsFile)

    content = filetools.read(str(sample))
    assert "line1" in content
    assert closed_flags == [True], "xbmcvfs.File was never closed by filetools.read()"


def test_filetools_write_is_atomic_and_preserves_original_on_failure(tmp_path, monkeypatch):
    """filetools.write() on local files must write via temp file + os.replace and preserve original on crash."""
    from core import filetools

    target = tmp_path / "important.json"
    original_payload = '{"keep": "intact"}'
    target.write_text(original_payload, encoding="utf-8")

    replace_calls = []
    real_replace = os.replace

    def _spy_replace(src, dst):
        replace_calls.append((src, dst))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _spy_replace)

    assert filetools.write(str(target), '{"updated": true}') is True
    assert target.read_text(encoding="utf-8") == '{"updated": true}'
    assert len(replace_calls) == 1, "filetools.write() did not use atomic os.replace()"
    assert replace_calls[0][1] == str(target)
    assert replace_calls[0][0] != str(target)

    # Simulate mid-write failure: original file must remain untouched and no .tmp leftover
    real_open = open

    class _FailingWriter:
        def __init__(self, f):
            self._f = f

        def write(self, data):
            self._f.write(data[:4])
            raise OSError("simulated power loss mid-write")

        def flush(self):
            self._f.flush()

        def close(self):
            self._f.close()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

    def _failing_open(path, mode="r", *args, **kwargs):
        f = real_open(path, mode, *args, **kwargs)
        if "w" in mode:
            return _FailingWriter(f)
        return f

    monkeypatch.setattr("builtins.open", _failing_open)
    assert filetools.write(str(target), '{"broken": "half"}', silent=True) is False
    assert target.read_text(encoding="utf-8") == '{"updated": true}'
    assert list(tmp_path.glob("*.tmp")) == []


def test_jsontools_update_node_backups_corrupt_and_recovers_from_valid_bk(tmp_path, monkeypatch):
    """jsontools.update_node must preserve corrupt data in .bk, log no false error, and recover valid .bk."""
    from core import jsontools
    from platformcode import logger

    errors = []
    monkeypatch.setattr(logger, "error", lambda *a, **kw: errors.append(" ".join(str(x) for x in a)))

    # Case 1: corrupt primary JSON with no valid .bk -> must create .bk without spurious save error
    corrupt_file = tmp_path / "chan_data.json"
    corrupt_file.write_text("{corrupt json", encoding="utf-8")

    ok, _ = jsontools.update_node({"url": "https://new.example"}, "chan_data.json", "url", path=str(tmp_path), silent=True)
    assert ok is True
    bk_file = tmp_path / "chan_data.json.bk"
    assert bk_file.exists(), "Corrupt JSON was overwritten without creating .bk backup"
    assert bk_file.read_text(encoding="utf-8") == "{corrupt json"
    assert not any("error saving the file" in e.lower() for e in errors), f"False save error logged: {errors}"

    # Case 2: corrupt primary JSON with an existing VALID .bk -> must recover sibling nodes from .bk
    rec_file = tmp_path / "prefs_data.json"
    rec_bk = tmp_path / "prefs_data.json.bk"
    rec_file.write_text("{truncated", encoding="utf-8")
    rec_bk.write_text(json.dumps({"saved_searches": ["matrix"], "settings": {"lang": "it"}}), encoding="utf-8")

    ok2, _ = jsontools.update_node("https://host.example", "prefs_data.json", "url", path=str(tmp_path), silent=True)
    assert ok2 is True
    merged = json.loads(rec_file.read_text(encoding="utf-8"))
    assert merged["url"] == "https://host.example"
    assert merged["saved_searches"] == ["matrix"], "Sibling node lost instead of recovered from valid .bk"
    assert merged["settings"] == {"lang": "it"}


def test_httptools_skips_cookie_write_when_unchanged_and_saves_atomically(tmp_path, monkeypatch):
    """downloadpage() must skip save_cookies() when no Set-Cookie/cookies returned, and save atomically when changed."""
    from core import httptools
    from lib import requests
    from lib.requests.adapters import BaseAdapter

    cookie_path = tmp_path / "cookies.dat"
    monkeypatch.setattr(httptools, "cookies_file", str(cookie_path))
    httptools.reset_circuit_breaker()

    save_calls = []
    real_save_cookies = httptools.save_cookies

    def _spy_save_cookies(*args, **kwargs):
        save_calls.append(True)
        return real_save_cookies(*args, **kwargs)

    monkeypatch.setattr(httptools, "save_cookies", _spy_save_cookies)

    class _CookieAdapter(BaseAdapter):
        def __init__(self, send_cookie=False):
            super().__init__()
            self.send_cookie = send_cookie

        def send(self, request, **kwargs):
            resp = requests.Response()
            resp.status_code = 200
            resp.url = request.url
            resp.request = request
            resp._content = b"ok"
            resp.encoding = "utf-8"
            if self.send_cookie:
                resp.headers["Set-Cookie"] = "cf_clearance=abc123; Path=/"
                resp.cookies.set("cf_clearance", "abc123", domain="cookie.example.com", path="/")
            return resp

        def close(self):
            pass

    def _session_with(adapter):
        def _factory():
            s = requests.Session()
            s.mount("http://", adapter)
            s.mount("https://", adapter)
            return s
        return _factory

    # 5 requests without Set-Cookie -> 0 disk writes to cookies.dat
    monkeypatch.setattr(requests, "session", _session_with(_CookieAdapter(send_cookie=False)))
    for i in range(5):
        r = httptools.downloadpage(f"https://cookie.example.com/p{i}", use_requests=True, alfa_s=True)
        assert r.success is True
    assert len(save_calls) == 0, f"save_cookies() called {len(save_calls)} times without any cookie update!"

    # 1 request WITH Set-Cookie -> saves atomically via os.replace
    replace_calls = []
    real_replace = os.replace

    def _spy_replace(src, dst):
        replace_calls.append((src, dst))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _spy_replace)
    monkeypatch.setattr(requests, "session", _session_with(_CookieAdapter(send_cookie=True)))

    r2 = httptools.downloadpage("https://cookie.example.com/login", use_requests=True, alfa_s=True)
    assert r2.success is True
    assert len(save_calls) == 1
    assert len(replace_calls) == 1, "save_cookies() did not use atomic os.replace()"
    assert replace_calls[0][1] == str(cookie_path)
    assert cookie_path.is_file()
