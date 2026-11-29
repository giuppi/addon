# -*- coding: utf-8 -*-
"""Milestone 9 (C2-04) deterministic tests: playback/resolver dialog cleanup, autoplay & watched tracker."""

import sys
import threading
import types
import xbmc
import xbmcplugin


def test_resolve_video_urls_closes_progress_on_errors_and_cancel(monkeypatch):
    """resolve_video_urls_for_playing must close DialogProgress on None priority, import failure, and cancel."""
    from core import servertools
    from platformcode import config, platformtools

    created_dialogs = []

    class _TrackingDialog:
        def __init__(self, cancel_after=99):
            self.closed = False
            self.updates = []
            self.cancel_after = cancel_after
            created_dialogs.append(self)

        def update(self, pct, msg=""):
            self.updates.append((pct, msg))

        def iscanceled(self):
            return len(self.updates) >= self.cancel_after

        def close(self):
            self.closed = True

    # Case 1: resolve_priority is None AND server module does not exist -> no TypeError/AttributeError, closes dialog
    monkeypatch.setattr(
        servertools,
        "get_server_parameters",
        lambda s: {"name": "FakeSrv", "free": True, "premium": []},
    )
    monkeypatch.setattr(
        config,
        "get_localized_string",
        lambda sid: "Resolving %s" if sid in (70180, 60004, 60009) else f"msg_{sid}",
    )
    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: None if name == "resolve_priority" else default,
    )
    monkeypatch.setattr(
        platformtools,
        "dialog_progress",
        lambda heading, msg="": _TrackingDialog(),
    )

    urls, exists, err = servertools.resolve_video_urls_for_playing(
        "nonexistent_srv_xyz", "https://example.com/v1", muestra_dialogo=True
    )
    assert urls == []
    assert exists is False
    assert created_dialogs[-1].closed is True

    # Case 2: missing debrider module + cancel check stops remaining options and closes dialog
    fake_srv = types.ModuleType("servers.fakesrv_m9")
    calls = []
    fake_srv.test_video_exists = lambda page_url: (True, "")
    fake_srv.get_video_url = lambda page_url, video_password="": calls.append("free") or []
    monkeypatch.setitem(sys.modules, "servers.fakesrv_m9", fake_srv)

    monkeypatch.setattr(
        servertools,
        "get_server_parameters",
        lambda s: {
            "name": "FakeSrv" if s == "fakesrv_m9" else "DebridX",
            "free": True,
            "premium": ["missing_debrider_m9"],
        },
    )
    monkeypatch.setattr(
        config,
        "get_localized_string",
        lambda sid: "Resolving %s" if sid in (70180, 60004, 60009) else f"msg_{sid}",
    )
    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: (
            True if (name == "premium" and server == "missing_debrider_m9") else
            0 if name == "resolve_priority" else default
        ),
    )

    urls2, exists2, _ = servertools.resolve_video_urls_for_playing(
        "fakesrv_m9", "https://example.com/v2", muestra_dialogo=True
    )
    assert exists2 is False
    assert created_dialogs[-1].closed is True

    # Case 3: cancel before second option prevents second call and closes dialog
    calls.clear()
    monkeypatch.setattr(
        platformtools,
        "dialog_progress",
        lambda heading, msg="": _TrackingDialog(cancel_after=1),
    )
    fake_deb = types.ModuleType("servers.debriders.missing_debrider_m9")
    fake_deb.get_video_url = lambda **kw: calls.append("debrid") or [["1080p", "https://ok/v.mp4"]]
    monkeypatch.setitem(sys.modules, "servers.debriders.missing_debrider_m9", fake_deb)

    urls3, exists3, _ = servertools.resolve_video_urls_for_playing(
        "fakesrv_m9", "https://example.com/v3", muestra_dialogo=True
    )
    assert calls == ["free"]
    assert exists3 is False
    assert created_dialogs[-1].closed is True


def test_autoplay_does_not_mutate_item_class_and_waits_for_player_start(monkeypatch):
    """autoplay.start() must never mutate Item.autoplay on class and must wait briefly for player start."""
    from core import autoplay
    from core.item import Item
    from platformcode import config, platformtools

    # Ensure clean class attribute baseline
    if hasattr(Item, "autoplay"):
        delattr(Item, "autoplay")

    fake_ch = types.ModuleType("channels.fakech_m9")
    fake_ch.play = lambda it: [it]
    monkeypatch.setitem(sys.modules, "channels.fakech_m9", fake_ch)

    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: (
            True if name == "autoplay" else
            0 if name == "default_action" else default
        ),
    )
    monkeypatch.setattr(autoplay, "servername", lambda s: s)
    monkeypatch.setattr(platformtools, "dialog_notification", lambda *a, **kw: None)
    monkeypatch.setattr(xbmc, "getInfoLabel", lambda label: "")

    played_servers = []
    playing_checks = [0]

    def _fake_play_video(it, autoplay=False, **kw):
        played_servers.append(it.server)

    def _delayed_is_playing():
        if not played_servers:
            return False
        playing_checks[0] += 1
        # Simulate Kodi opening HLS stream ~0.5s after play_video()
        return playing_checks[0] >= 3

    class _FastMonitor:
        def waitForAbort(self, sec=0):
            return False

        def abortRequested(self):
            return False

    monkeypatch.setattr(platformtools, "play_video", _fake_play_video)
    monkeypatch.setattr(platformtools, "is_playing", _delayed_is_playing)
    monkeypatch.setattr(xbmc, "Monitor", _FastMonitor)

    items = [
        Item(channel="fakech_m9", action="play", server="streamtape", url="https://a/1"),
        Item(channel="fakech_m9", action="play", server="doodstream", url="https://b/2"),
    ]
    parent = Item(channel="fakech_m9", action="findvideos")

    autoplay.start(items, parent)

    assert not hasattr(Item, "autoplay"), "Item class attribute 'autoplay' was mutated!"
    assert len(played_servers) == 1, f"Autoplay prematurely fell back to 2nd mirror: {played_servers}"


def test_play_video_does_not_mutate_default_headers_and_handles_oob_selection(monkeypatch):
    """play_video() must not mutate httptools.default_headers, must resolve(False) on strm inputstream fail, and guard OOB selection."""
    from core import httptools
    from core.item import Item
    from platformcode import config, platformtools

    orig_headers = httptools.default_headers.copy()
    resolved_calls = []

    monkeypatch.setattr(sys, "argv", ["plugin://plugin.video.s4me/", "1", ""])
    monkeypatch.setattr(
        xbmcplugin,
        "setResolvedUrl",
        lambda handle, succeeded, listitem: resolved_calls.append((handle, succeeded)),
    )
    monkeypatch.setattr(platformtools, "install_inputstream", lambda: False)
    monkeypatch.setattr(
        platformtools,
        "get_dialogo_opciones",
        lambda item, da, strm, ap: (["Play HLS"], [["hls", "https://cdn.example/master.m3u8"]], 0, False),
    )
    monkeypatch.setattr(platformtools, "get_seleccion", lambda da, op, sel, urls: 0)
    monkeypatch.setattr(platformtools, "set_opcion", lambda item, sel, op, urls: False)
    orig_get_setting = config.get_setting
    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: (
            0 if name == "default_action" else orig_get_setting(name, channel, server, default)
        ),
    )

    try:
        item = Item(
            channel="testch",
            action="play",
            title="Test",
            url="https://embed.example/v/1",
            referer="https://channel.example/page",
            server="directo",
        )
        platformtools.play_video(item, strm=True)

        assert httptools.default_headers == orig_headers, (
            f"httptools.default_headers was mutated: {httptools.default_headers}"
        )
        assert (1, False) in resolved_calls, (
            f"setResolvedUrl(False) not called when install_inputstream() failed on strm: {resolved_calls}"
        )

        # OOB selection in get_video_seleccionado must not raise IndexError
        monkeypatch.setattr(platformtools, "alert_no_disponible_server", lambda s: None)
        mediaurl, view, mpd, hls = platformtools.get_video_seleccionado(
            Item(server="directo"),
            seleccion=5,
            video_urls=[["720p", "https://cdn.example/v.mp4"]],
            autoplay=True,
        )
        assert mediaurl == ""
        assert view is False
    finally:
        httptools.default_headers.clear()
        httptools.default_headers.update(orig_headers)


def test_mark_auto_as_watched_daemon_safe_settings_and_nextdialog_info_path(tmp_path, monkeypatch):
    """mark_auto_as_watched must use daemon thread, safe settings, not open serverWindow on empty itemlist, and NextDialog accepts info_path."""
    from core.item import Item
    from platformcode import config, platformtools, xbmc_videolibrary

    opened_server_window = []
    started_threads = []
    real_thread = threading.Thread

    class _SpyThread(real_thread):
        def start(self):
            started_threads.append(self)
            super().start()

    monkeypatch.setattr(threading, "Thread", _SpyThread)
    monkeypatch.setattr(
        config,
        "get_setting",
        lambda name, channel="", server="", default=None: (
            True if (name == "mark_as_watched" and channel == "videolibrary") else
            None if name in ("watched_setting", "next_ep", "next_ep_seconds", "next_ep_type") else
            default
        ),
    )
    monkeypatch.setattr(platformtools, "is_playing", lambda: False)
    monkeypatch.setattr(platformtools, "set_played_time", lambda it: None)
    monkeypatch.setattr(platformtools, "serverWindow", lambda it, il: opened_server_window.append((it, il)))

    class _FastMonitor:
        def waitForAbort(self, sec=0):
            return True

        def abortRequested(self):
            return True

    monkeypatch.setattr(xbmc, "Monitor", _FastMonitor)

    item = Item(channel="testch", contentType="movie", title="Film", infoLabels={"tmdb_id": "123"})
    xbmc_videolibrary.mark_auto_as_watched(item)

    assert len(started_threads) == 1
    assert started_threads[0].daemon is True, "mark_as_watched_subThread must be a daemon thread"
    started_threads[0].join(timeout=2.0)
    assert opened_server_window == [], "serverWindow must not open when itemlist is empty or aborted"

    # NextDialog must accept explicit info_path without relying on mutable global INFO and close file cleanly
    nfo = tmp_path / "1x02.nfo"
    nfo.write_text(
        'https://example.com\n{"infoLabels": {"tvshowtitle": "Show", "season": 1, "episode": 2, "title": "Ep 2"}}',
        encoding="utf-8",
    )
    shown = []
    monkeypatch.setattr(xbmc_videolibrary.NextDialog, "show", lambda self: shown.append(True), raising=False)
    monkeypatch.setattr(xbmc_videolibrary.NextDialog, "setProperty", lambda self, k, v: None, raising=False)
    monkeypatch.setattr(xbmc_videolibrary, "INFO", "NON_EXISTENT_GLOBAL_PATH.nfo", raising=False)

    dlg = xbmc_videolibrary.NextDialog("NextDialog.xml", str(tmp_path), info_path=str(nfo))
    assert shown == [True]
    assert dlg is not None
