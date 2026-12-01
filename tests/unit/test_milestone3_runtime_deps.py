# -*- coding: utf-8 -*-
"""Milestone 3 unit tests: js2py/cloudscraper wrappers, Kodi 20-22 APIs, HLS & filename safety."""

import importlib
import os
import time

import pytest
import xbmc
import xbmcgui

from core import downloadtools, filetools, httptools
from core.item import Item
from platformcode import config, platformtools


# ---------------------------------------------------------------------------
# 1. Path hygiene & import tests (Python 3.11 / 3.12+ compatibility)
# ---------------------------------------------------------------------------


def test_entrypoints_append_lib_never_insert_zero():
    for rel_path in (
        "default.py",
        "service.py",
        "contextmenu.py",
        "platformcode/contextmenu/search.py",
        "platformcode/contextmenu/tvshow_options.py",
    ):
        with open(rel_path, encoding="utf-8") as fh:
            src = fh.read()
        assert "sys.path.insert(0, librerias)" not in src, f"{rel_path} still inserts lib/ at index 0"


def test_core_platformcode_specials_servers_import_cleanly():
    for mod_name in (
        "core.js_runtime",
        "core.hlsdl",
        "core.filetools",
        "core.downloadtools",
        "core.httptools",
        "platformcode.config",
        "platformcode.platformtools",
        "platformcode.updater",
        "platformcode.download_and_play",
        "platformcode.xbmc_videolibrary",
        "specials.downloads",
        "servers.doodstream",
        "servers.streamtape",
        "servers.mystream",
        "servers.uptobox",
        "servers.hdmario",
        "servers.vidxgo",
    ):
        mod = importlib.import_module(mod_name)
        assert mod is not None


# ---------------------------------------------------------------------------
# 2. js2py & cloudscraper fault-tolerant wrapper + timeout
# ---------------------------------------------------------------------------


def test_js_runtime_eval_timeout_and_unsupported_fallback(monkeypatch):
    from core import js_runtime

    class _SlowJs2Py:
        def disable_pyimport(self):
            pass

        def eval_js(self, code):
            time.sleep(0.5)
            return "late"

        class EvalJs:
            def __init__(self, *a, **kw):
                pass

            def execute(self, code):
                time.sleep(0.5)

    monkeypatch.setattr(js_runtime, "_load_js2py", lambda: _SlowJs2Py())
    with pytest.raises(js_runtime.JSRuntimeError) as exc:
        js_runtime.eval_js("while(true){}", timeout=0.05)
    assert exc.value.code == "E_NET_TIMEOUT"

    monkeypatch.setattr(
        js_runtime,
        "_load_js2py",
        lambda: (_ for _ in ()).throw(js_runtime.JSRuntimeError("E_JS_UNSUPPORTED", "unsupported")),
    )
    with pytest.raises(js_runtime.JSRuntimeError) as exc2:
        js_runtime.eval_js("1+1", timeout=0.5)
    assert exc2.value.code == "E_JS_UNSUPPORTED"


def test_js_runtime_disables_pyimport(monkeypatch):
    from core import js_runtime

    calls = []

    class _FakeJs2Py:
        def disable_pyimport(self):
            calls.append("disable_pyimport")

        def eval_js(self, code):
            calls.append(("eval_js", code))
            return "ok"

    monkeypatch.setattr(js_runtime, "_load_js2py", lambda: _FakeJs2Py())
    res = js_runtime.eval_js("'ok'", timeout=1.0)
    assert res == "ok"
    assert calls[0] == "disable_pyimport"


def test_cloudscraper_wrapper_fallback_to_native_and_requests(monkeypatch):
    from core import js_runtime

    monkeypatch.setattr(js_runtime, "is_js2py_available", lambda: False)
    seen = {}

    class _FakeCS:
        @staticmethod
        def create_scraper(**kwargs):
            seen["kwargs"] = kwargs
            return "FAKE_SCRAPER"

    monkeypatch.setattr(js_runtime, "_load_cloudscraper", lambda: _FakeCS)
    sess = js_runtime.create_cloudscraper_session()
    assert sess == "FAKE_SCRAPER"
    assert seen["kwargs"].get("interpreter") == "native"

    def _boom(**kwargs):
        raise RuntimeError("cloudscraper broken")

    monkeypatch.setattr(_FakeCS, "create_scraper", _boom)
    fallback_sess = js_runtime.create_cloudscraper_session(fallback_to_requests=True)
    assert hasattr(fallback_sess, "get") and hasattr(fallback_sess, "post")


def test_httptools_cloudscraper_uses_safe_wrapper(monkeypatch):
    from core import js_runtime
    from lib import requests
    from lib.requests.adapters import BaseAdapter

    class _OkAdapter(BaseAdapter):
        def send(self, request, **kwargs):
            r = requests.Response()
            r.status_code = 200
            r.url = request.url
            r._content = b"cf-ok"
            r.request = request
            return r

        def close(self):
            pass

    def _fake_cs_session(**kwargs):
        s = requests.Session()
        s.mount("https://", _OkAdapter())
        return s

    called = []
    monkeypatch.setattr(
        js_runtime,
        "create_cloudscraper_session",
        lambda **kw: called.append(kw) or _fake_cs_session(),
    )
    resp = httptools.downloadpage("https://example.com/cf", cloudscraper=True, alfa_s=True)
    assert resp.success is True
    assert resp.data == "cf-ok"
    assert len(called) == 1


def test_hdmario_uses_pure_python_jsunpack():
    from lib import jsunpack

    packed = (
        "eval(function(p,a,c,k,e,d){while(c--)if(k[c])p=p.replace("
        "new RegExp('\\\\b'+c.toString(a)+'\\\\b','g'),k[c]);return p}"
        "('0.1(\"2\",\"3\")',4,4,'xhr|setRequestHeader|X-Secure-Proof|abc123'.split('|'),0,{}))"
    )
    unpacked = jsunpack.unpack(packed)
    assert "X-Secure-Proof" in unpacked and "abc123" in unpacked


# ---------------------------------------------------------------------------
# 3. Kodi 20 / 21 / 22 deprecated API updates (with Kodi 19 fallback)
# ---------------------------------------------------------------------------


def test_platformtools_set_infolabels_uses_infotag_on_kodi_20_plus(monkeypatch):
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "21.1" if label == "System.BuildVersion" else "")
    li = xbmcgui.ListItem("Test Movie")
    item = Item(
        title="Test Movie",
        infoLabels={
            "title": "Test Movie",
            "year": "2024",
            "rating": "8.5",
            "votes": "1200",
            "duration": "120",
            "genre": "Action, Sci-Fi",
            "mediatype": "movie",
            "imdbnumber": "tt1234567",
            "tmdb_id": "999",
            "castandrole": [("Actor One", "Hero", "thumb.jpg", 0)],
        },
    )

    platformtools.set_infolabels(li, item)
    tag = li.getVideoInfoTag()
    assert tag.fields["title"] == "Test Movie"
    assert tag.fields["year"] == 2024
    assert tag.fields["rating"] == 8.5
    assert tag.fields["votes"] == 1200
    assert tag.fields["genre"] == ["Action", "Sci-Fi"]
    assert tag.fields["mediatype"] == "movie"
    assert li.info == {}  # legacy setInfo not called on Kodi >= 20


def test_platformtools_set_infolabels_falls_back_on_kodi_19(monkeypatch):
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "19.5" if label == "System.BuildVersion" else "")
    li = xbmcgui.ListItem("Legacy Movie")
    item = Item(title="Legacy Movie", infoLabels={"title": "Legacy Movie", "year": 2021, "mediatype": "movie"})

    platformtools.set_infolabels(li, item)
    assert "video" in li.info
    assert li.info["video"]["title"] == "Legacy Movie"


def test_platformtools_render_items_uses_infotag_resumepoint_on_kodi_20_plus(monkeypatch):
    import sys
    import xbmcplugin

    captured = []
    monkeypatch.setattr(sys, "argv", ["plugin://plugin.video.s4me/", "1", ""])
    monkeypatch.setattr(xbmcplugin, "addDirectoryItems", lambda handle, items, total=None: captured.extend(items))
    monkeypatch.setattr(platformtools, "get_played_time", lambda item: 125)
    monkeypatch.setattr(platformtools, "set_view_mode", lambda *a, **k: None)

    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "21.3" if label == "System.BuildVersion" else "")
    platformtools.render_items([Item(title="Movie", action="play")], Item(channel="special", action=""))
    li_kodi21 = captured[-1][1]
    assert li_kodi21.getVideoInfoTag().fields.get("resumetime") == 125.0
    assert "ResumeTime" not in li_kodi21.properties

    captured.clear()
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "19.5" if label == "System.BuildVersion" else "")
    platformtools.render_items([Item(title="Movie", action="play")], Item(channel="special", action=""))
    li_kodi19 = captured[-1][1]
    assert li_kodi19.properties.get("ResumeTime") == "125"


def test_config_get_platform_supports_kodi_22(monkeypatch):
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "22.0" if label == "System.BuildVersion" else "")
    plat = config.get_platform(True)
    assert plat["num_version"] == 22.0
    assert plat["platform"].startswith("kodi-")


def test_platformcode_uses_xbmcvfs_not_removed_xbmc_path_methods():
    for rel_path in (
        "platformcode/config.py",
        "platformcode/backup.py",
        "platformcode/download_and_play.py",
        "platformcode/elementum_download.py",
        "platformcode/envtal.py",
        "platformcode/keymaptools.py",
        "platformcode/platformtools.py",
        "platformcode/updater.py",
        "platformcode/xbmc_videolibrary.py",
        "platformcode/contextmenu/search.py",
        "platformcode/contextmenu/tvshow_options.py",
    ):
        with open(rel_path, encoding="utf-8") as fh:
            code_lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
        src = "".join(code_lines)
        assert "xbmc.translatePath(" not in src, f"{rel_path} calls deprecated xbmc.translatePath"
        assert "xbmc.makeLegalFilename(" not in src, f"{rel_path} calls deprecated xbmc.makeLegalFilename"


# ---------------------------------------------------------------------------
# 4. HLS chunk timeout, clean UI cancel & filename sanitization
# ---------------------------------------------------------------------------


def test_filename_sanitization_and_safe_join(tmp_path):
    assert downloadtools.limpia_nombre_caracteres_especiales('a\\b/c:d*e?f"g<h>i|j') == "abcdefghij"
    assert downloadtools.limpia_nombre_sin_acentos("città più") == "citta piu"

    clean = filetools.sanitize_filename("../../evil:name*?.mp4")
    assert "/" not in clean and "\\" not in clean and ".." not in clean and ":" not in clean

    safe = filetools.safe_join(str(tmp_path), "Show [tt1]/1x01 - Pilot: Part 1?.mp4")
    assert os.path.commonpath([str(tmp_path), safe]) == str(tmp_path)

    with pytest.raises(ValueError):
        filetools.safe_join(str(tmp_path), "../../outside.mp4")


def test_hlsdl_chunk_timeout_and_clean_ui_cancel(monkeypatch, tmp_path):
    from core import hlsdl
    from lib import requests

    seen_timeouts = []
    cancel_state = {"canceled": False}

    class _FakeResp:
        def __init__(self, text="", chunks=None):
            self.text = text
            self._chunks = chunks or []
            self.status_code = 200

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size=65536):
            for ch in self._chunks:
                yield ch

        def close(self):
            pass

    class _FakeSession:
        def __init__(self):
            self.headers = {}

        def mount(self, *a, **kw):
            pass

        def get(self, url, timeout=None, stream=False):
            seen_timeouts.append((url, timeout, stream))
            if url.endswith("playlist.m3u8"):
                return _FakeResp(
                    text="#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nseg0.ts\n#EXTINF:4,\nseg1.ts\n#EXT-X-ENDLIST\n"
                )
            cancel_state["canceled"] = True
            return _FakeResp(chunks=[b"abc", b"def"])

    monkeypatch.setattr(requests, "Session", _FakeSession)

    class _CancelProgress:
        def __init__(self):
            self.created = False
            self.closed = False

        def create(self, *a, **kw):
            self.created = True

        def update(self, *a, **kw):
            pass

        def iscanceled(self):
            return cancel_state["canceled"]

        def close(self):
            self.closed = True

    prog = _CancelProgress()
    dest_ts = str(tmp_path / "video.ts")
    res = hlsdl.download_hls_python(
        "https://cdn.example.com/playlist.m3u8",
        dest_ts,
        workers=2,
        chunk_timeout=7,
        progress=prog,
    )

    assert res is None
    assert prog.created is True and prog.closed is True
    assert hlsdl.was_canceled() is True
    seg_calls = [t for u, t, st in seen_timeouts if u.endswith(".ts")]
    assert seg_calls and all(isinstance(t, tuple) and t[1] == 7 for t in seg_calls)


def test_specials_downloads_hls_returns_canceled_and_blocks_traversal(monkeypatch, tmp_path):
    from core import hlsdl
    from specials import downloads

    dl_root = tmp_path / "downloads"
    list_root = tmp_path / "list"
    dl_root.mkdir()
    list_root.mkdir()

    monkeypatch.setattr(downloads, "DOWNLOAD_PATH", str(dl_root))
    monkeypatch.setattr(downloads, "DOWNLOAD_LIST_PATH", str(list_root))
    monkeypatch.setattr(downloads, "update_json", lambda *a, **kw: None)
    monkeypatch.setattr(downloads, "save_server_statistics", lambda *a, **kw: None)
    monkeypatch.setattr(platformtools, "dialog_notification", lambda *a, **kw: None)
    monkeypatch.setattr(hlsdl, "download", lambda *a, **kw: None)
    monkeypatch.setattr(hlsdl, "was_canceled", lambda: True)

    item = Item(
        title="Movie",
        fulltitle="Movie",
        channel="test",
        server="directo",
        downloadFilename="Movie [test]",
        path=str(list_root / "item.json"),
    )
    res = downloads.download_hls("https://example.com/master.m3u8", item)
    assert res["downloadStatus"] == downloads.STATUS_CODES.canceled

    bad_item = Item(
        title="Evil",
        fulltitle="Evil",
        channel="test",
        server="directo",
        downloadFilename="../../evil:movie",
        path=str(list_root / "bad.json"),
    )
    res_bad = downloads.download_hls("https://example.com/master.m3u8", bad_item)
    assert res_bad["downloadStatus"] == downloads.STATUS_CODES.error

    # write_json must sanitize naming and stay inside DOWNLOAD_LIST_PATH
    item2 = Item(
        title="../../escape",
        fulltitle="../../escape:title",
        channel="test",
        infoLabels={"IMDBNumber": "tt0001"},
    )
    downloads.write_json(item2)
    assert os.path.commonpath([str(list_root), os.path.abspath(item2.path)]) == str(list_root)


def test_cloudscraper_403_auto_refresh_does_not_deadlock(monkeypatch):
    """Reproduces MINIX U9-H infinite hang: CloudScraper 403 retry self-deadlocks on current_concurrent_requests."""
    import threading
    from core import js_runtime
    from lib import cloudscraper

    scraper = cloudscraper.create_scraper(
        interpreter="native",
        auto_refresh_on_403=True,
        max_403_retries=1,
        min_request_interval=0,
        enable_stealth=False,
    )

    class _Resp:
        def __init__(self, code):
            self.status_code = code
            self.is_redirect = False
            self.headers = {}
            self.text = "Forbidden"
            self.content = b"Forbidden"

    calls = []

    def _fake_perform(method, url, *args, **kwargs):
        calls.append(url)
        return _Resp(403 if len(calls) == 1 else 200)

    monkeypatch.setattr(scraper, "perform_request", _fake_perform)
    monkeypatch.setattr(scraper, "_refresh_session", lambda url: True)

    box = {}

    def _run():
        box["resp"] = scraper.get("https://v.vidxgo.co/t/46000907", timeout=(4, 5))

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout=1.5)

    assert not th.is_alive(), "CloudScraper self-deadlocked on 403 auto_refresh_on_403!"
    assert box["resp"].status_code == 200
    assert js_runtime.create_cloudscraper_session().auto_refresh_on_403 is False


def test_vidxgo_resolve_bounded_and_uses_tuple_timeout(monkeypatch):
    """_vidxgo_resolve must use tuple timeouts and stop within bounded deadline on CF 403 sweep."""
    import time
    from servers import vidxgo

    seen_timeouts = []
    fake_clock = [0.0]

    class _FakeResp:
        status_code = 403
        headers = {"cf-mitigated": "challenge"}
        text = "Just a moment... cloudflare"

    class _FakeSession:
        def get(self, url, headers=None, timeout=None):
            seen_timeouts.append(timeout)
            fake_clock[0] += 6.0  # simulate slow 6s per attempt
            return _FakeResp()

    monkeypatch.setattr(vidxgo, "_tls_cache_load", lambda: None)
    monkeypatch.setattr(vidxgo, "_build_vidxgo_session", lambda cand: _FakeSession())
    monkeypatch.setattr(time, "monotonic", lambda: fake_clock[0])

    r, u, s = vidxgo._vidxgo_resolve(["https://v.vidxgo.co/t/46000907"], {})

    assert r is None
    assert seen_timeouts and all(isinstance(t, tuple) and len(t) == 2 for t in seen_timeouts)
    # 15s budget -> stops before sweeping all 5 candidates at 6s each (<= 3 calls)
    assert len(seen_timeouts) <= 3


def test_service_patches_all_xbmcvfs_path_helpers():
    """service.py must patch translatePath, validatePath and makeLegalFilename like default.py."""
    import pathlib

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    src = (repo_root / "service.py").read_text(encoding="utf-8", errors="replace")
    assert "xbmc.translatePath = xbmcvfs.translatePath" in src
    assert "xbmc.validatePath = xbmcvfs.validatePath" in src
    assert "xbmc.makeLegalFilename = xbmcvfs.makeLegalFilename" in src


def test_updater_points_to_fork_and_channels_json_is_valid():
    """Fork master updater must target giuppi/addon and channels.json must remain valid JSON."""
    import json
    import pathlib
    from platformcode import updater

    assert updater.user == "giuppi"
    assert updater.repo == "addon"
    assert updater.branch == "master"

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    data = json.loads((repo_root / "channels.json").read_text(encoding="utf-8"))
    assert isinstance(data.get("direct"), dict)
    assert isinstance(data.get("findhost"), dict)


def test_updater_check_prevents_concurrent_runs(monkeypatch):
    """Concurrent updater.check() calls must skip immediately instead of racing on addon-master."""
    import threading
    from platformcode import updater

    entered = threading.Event()
    release = threading.Event()
    calls = []

    def _slow_load_commits(page=1):
        calls.append(page)
        entered.set()
        release.wait(timeout=2.0)
        return []

    monkeypatch.setattr(config, "get_setting", lambda key, *a, **k: True if key == "addon_update_enabled" else "")
    monkeypatch.setattr(updater, "loadCommits", _slow_load_commits)

    t1 = threading.Thread(target=updater.check, kwargs={"background": False})
    t1.start()
    assert entered.wait(timeout=2.0)

    res2 = updater.check(background=False)
    release.set()
    t1.join(timeout=2.0)

    assert res2 == (False, False)
    assert len(calls) == 1
