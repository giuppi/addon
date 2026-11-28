# -*- coding: utf-8 -*-
"""Milestone 2 unit tests: service abort responsiveness, worker caps, and dialog cleanup."""

import threading
import time
import types

import pytest
import xbmc
import xbmcgui

from core.item import Item
from platformcode import config, launcher, platformtools, xbmc_videolibrary
from specials import globalsearch, search
import service


# ---------------------------------------------------------------------------
# (a) service.py immediate exit on abortRequested() & non-blocking startup
# ---------------------------------------------------------------------------


def test_service_run_exits_immediately_when_abort_requested(monkeypatch):
    class _AbortedMonitor:
        def __init__(self):
            self.wait_calls = 0

        def abortRequested(self):
            return True

        def waitForAbort(self, timeout=0):
            self.wait_calls += 1
            return True

    pending_calls = []
    monkeypatch.setattr(service.schedule, "run_pending", lambda: pending_calls.append(1))
    monitor = _AbortedMonitor()

    service.run_service(monitor=monitor)

    assert pending_calls == []
    assert monitor.wait_calls == 0


def test_service_run_exits_on_wait_for_abort_and_joins_with_bounded_timeout(monkeypatch):
    class _OneTickMonitor:
        def __init__(self):
            self.wait_calls = []

        def abortRequested(self):
            return False

        def waitForAbort(self, timeout=0):
            self.wait_calls.append(timeout)
            return True

    stuck_event = threading.Event()
    stuck_thread = threading.Thread(target=stuck_event.wait, args=(5.0,), daemon=True)
    stuck_thread.start()
    monkeypatch.setattr(service, "threads", [stuck_thread])
    monkeypatch.setattr(service.schedule, "run_pending", lambda: None)

    t0 = time.monotonic()
    try:
        service.run_service(monitor=_OneTickMonitor(), join_timeout=0.05)
    finally:
        stuck_event.set()
    elapsed = time.monotonic() - t0

    assert elapsed < 1.0


def test_addon_monitor_init_uses_wait_for_abort_not_xbmc_sleep(monkeypatch):
    sleep_calls = []
    wait_calls = []
    bg_updates = []

    monkeypatch.setattr(xbmc, "sleep", lambda ms: sleep_calls.append(ms))
    monkeypatch.setattr(service, "needsReload", False)
    monkeypatch.setattr(service, "run_threaded", lambda fn, args: bg_updates.append((fn, args)))
    monkeypatch.setattr(service, "get_ua_list", lambda: None)
    monkeypatch.setattr(service, "updaterCheck", lambda: None)

    orig_get_setting = config.get_setting

    def _fake_get_setting(name, channel="", server="", default=None):
        if name == "update_wait" and channel == "videolibrary":
            return 2  # 20000 ms
        if name == "update" and channel == "videolibrary":
            return 1
        return orig_get_setting(name, channel=channel, server=server, default=default)

    monkeypatch.setattr(config, "get_setting", _fake_get_setting)

    def _aborting_wait(self, timeout=0):
        wait_calls.append(timeout)
        self._aborted = True
        return True

    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", _aborting_wait)

    mon = service.AddonMonitor()

    assert sleep_calls == []
    assert wait_calls == [20.0]
    assert bg_updates == []
    assert mon.abortRequested() is True


# ---------------------------------------------------------------------------
# (b) Global search worker concurrency cap & lock/busy-wait safety
# ---------------------------------------------------------------------------


def test_global_search_set_workers_bounded(monkeypatch):
    for mod in (search, globalsearch):
        monkeypatch.setattr(config, "get_setting", lambda name, *a, **kw: None if name == "thread_number" else 0)
        w_none = mod.set_workers()
        assert isinstance(w_none, int) and 1 <= w_none <= 8

        monkeypatch.setattr(config, "get_setting", lambda name, *a, **kw: 0 if name == "thread_number" else 0)
        w_zero = mod.set_workers()
        assert isinstance(w_zero, int) and 1 <= w_zero <= 8

        monkeypatch.setattr(config, "get_setting", lambda name, *a, **kw: 64 if name == "thread_number" else 0)
        w_high = mod.set_workers()
        assert isinstance(w_high, int) and 1 <= w_high <= 8

        monkeypatch.setattr(config, "get_setting", lambda name, *a, **kw: 3 if name == "thread_number" else 0)
        assert mod.set_workers() == 3


def test_globalsearch_update_releases_lock_when_exit_is_true():
    win = globalsearch.SearchWindow()
    win.exit = True
    win.LOADING = types.SimpleNamespace(setVisible=lambda *a: None)

    # Must not deadlock when self.exit is True
    win.update("chan1", [], [])

    acquired = globalsearch.update_lock.acquire(blocking=False)
    try:
        assert acquired is True
    finally:
        if acquired:
            globalsearch.update_lock.release()


def test_globalsearch_get_actions_yields_all_without_busy_spin():
    win = globalsearch.SearchWindow()
    win.exit = False
    win.searchActions = []

    def _producer():
        time.sleep(0.02)
        win.append_search_actions(["a1", "a2", "a3"])

    win.thActions = threading.Thread(target=_producer, daemon=True)
    win.thActions.start()

    yielded = list(win.getActions())
    assert yielded == ["a1", "a2", "a3"]


# ---------------------------------------------------------------------------
# (c) Guaranteed DialogProgress / DialogProgressBG .close() on exception
# ---------------------------------------------------------------------------


def test_progress_dialog_context_manager_closes_on_exception(monkeypatch):
    created = []

    class _TrackingProgress(xbmcgui.DialogProgress):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgress", _TrackingProgress)

    with pytest.raises(RuntimeError, match="boom"):
        with platformtools.progress_dialog("Heading", "Body") as dlg:
            assert dlg.closed is False
            raise RuntimeError("boom")

    assert len(created) == 1
    assert created[0].closed is True


def test_handle_wait_closes_dialog_on_exception_and_handles_zero(monkeypatch):
    created = []

    class _TrackingProgress(xbmcgui.DialogProgress):
        def __init__(self):
            super().__init__()
            created.append(self)

        def update(self, *args, **kwargs):
            raise RuntimeError("ui error")

    monkeypatch.setattr(xbmcgui, "DialogProgress", _TrackingProgress)

    with pytest.raises(RuntimeError, match="ui error"):
        platformtools.handle_wait(3, "srv", "wait")

    assert len(created) == 1
    assert created[0].closed is True

    # time_to_wait <= 0 must not raise ZeroDivisionError
    class _OkProgress(xbmcgui.DialogProgress):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgress", _OkProgress)
    assert platformtools.handle_wait(0, "srv", "wait") is True


def test_launcher_findvideos_closes_progress_bg_on_base_exception(monkeypatch):
    created = []

    class _TrackingBG(xbmcgui.DialogProgressBG):
        def __init__(self):
            super().__init__()
            created.append(self)

    class _BrokenChannel:
        __name__ = "channels.broken"
        __file__ = "broken.py"

        def findvideos(self, item):
            raise KeyboardInterrupt("aborted")

    monkeypatch.setattr(xbmcgui, "DialogProgressBG", _TrackingBG)
    monkeypatch.setattr(launcher, "importChannel", lambda item: _BrokenChannel())

    with pytest.raises(KeyboardInterrupt):
        launcher.findvideos(Item(channel="broken", action="findvideos"))

    assert len(created) == 1
    assert created[0].closed is True


def test_search_channel_search_closes_dialog_on_cancel_and_exception(monkeypatch):
    created = []

    class _CancelingProgress(xbmcgui.DialogProgress):
        def __init__(self):
            super().__init__()
            self.canceled = True
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgress", _CancelingProgress)
    monkeypatch.setattr(search, "get_channels", lambda item: (["fakechan"], ["FakeChan"]))
    monkeypatch.setattr(config, "get_localized_string", lambda code: "%s" if code in (30993, 70744) else str(code))

    import builtins
    orig_import = builtins.__import__
    fake_mod = types.SimpleNamespace(mainlist=lambda it: [Item(channel="fakechan", action="search")])
    monkeypatch.setattr(
        builtins,
        "__import__",
        lambda name, *a, **kw: fake_mod if name == "channels.fakechan" else orig_import(name, *a, **kw),
    )

    res = search.channel_search(Item(channel="search", title="test", text="test", mode="all"))
    assert res == []
    assert len(created) == 1
    assert created[0].closed is True


def test_service_check_for_update_closes_dialog_bg_on_exception(monkeypatch):
    created = []

    class _TrackingBG(xbmcgui.DialogProgressBG):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgressBG", _TrackingBG)
    monkeypatch.setattr(
        service.filetools,
        "walk",
        lambda *a, **kw: (_ for _ in ()).throw(KeyboardInterrupt("stop")),
    )

    with pytest.raises(KeyboardInterrupt):
        service.check_for_update(overwrite=True)

    assert len(created) == 1
    assert created[0].closed is True


def test_xbmc_videolibrary_clean_closes_progress_bg_on_exception(monkeypatch):
    created = []

    class _TrackingBG(xbmcgui.DialogProgressBG):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgressBG", _TrackingBG)
    monkeypatch.setattr(
        xbmc_videolibrary,
        "execute_sql_kodi",
        lambda sql: (_ for _ in ()).throw(RuntimeError("db locked")),
    )

    with pytest.raises(RuntimeError, match="db locked"):
        xbmc_videolibrary.clean(path_list=["/tmp/nonexistent"])

    assert len(created) == 1
    assert created[0].closed is True


def test_xbmc_videolibrary_update_uses_monitor_wait_for_abort(monkeypatch):
    sleep_calls = []
    wait_calls = []

    monkeypatch.setattr(xbmc, "sleep", lambda ms: sleep_calls.append(ms))
    monkeypatch.setattr(xbmc, "getCondVisibility", lambda cond: True)
    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", lambda self, t=0: wait_calls.append(t) or True)
    monkeypatch.setattr(xbmc_videolibrary, "get_data", lambda payload: {"result": "OK"})

    xbmc_videolibrary.update(folder_content="Film", folder="")

    assert sleep_calls == []
    assert wait_calls == [0.5]


def test_platformtools_render_items_caps_max_workers(monkeypatch):
    import sys
    import xbmcplugin
    from concurrent import futures

    captured_max_workers = []
    orig_executor = futures.ThreadPoolExecutor

    class _RecordingExecutor(orig_executor):
        def __init__(self, max_workers=None, **kwargs):
            captured_max_workers.append(max_workers)
            super().__init__(max_workers=max_workers, **kwargs)

    monkeypatch.setattr(futures, "ThreadPoolExecutor", _RecordingExecutor)
    monkeypatch.setattr(sys, "argv", ["plugin://plugin.video.s4me/", "1", ""])
    monkeypatch.setattr(xbmcplugin, "addDirectoryItems", lambda *a, **kw: True)
    monkeypatch.setattr(xbmcplugin, "endOfDirectory", lambda *a, **kw: None)
    monkeypatch.setattr(xbmcplugin, "setPluginCategory", lambda *a, **kw: None)
    monkeypatch.setattr(platformtools, "set_view_mode", lambda *a, **kw: None)

    items = [Item(channel="test", title=f"Item {i}") for i in range(25)]
    platformtools.render_items(items, Item(channel="special", action=""))

    assert len(captured_max_workers) == 1
    assert captured_max_workers[0] is not None and 1 <= captured_max_workers[0] <= 8


class _KodiControlList:
    """Kodi ControlList stub matching C++ bounds behavior (RuntimeError on out of range)."""

    def __init__(self, async_lag=False):
        self._items = []
        self._selected = 0
        self._async_lag = async_lag

    def addItems(self, items):
        if not self._async_lag:
            self._items.extend(items)

    def reset(self):
        self._items = []

    def size(self):
        return len(self._items)

    def getListItem(self, idx):
        if idx < 0 or idx >= len(self._items):
            raise RuntimeError("Index out of range")
        return self._items[idx]

    def getSelectedPosition(self):
        return self._selected if self._items else -1

    def selectItem(self, pos):
        self._selected = pos

    def isVisible(self):
        return True


def _make_search_window_for_test(monkeypatch, mode="search", async_lag=False):
    win = globalsearch.SearchWindow()
    win.exit = False
    win.item = Item(channel="globalsearch", mode=mode, text="Fall 2")
    win.channels = []
    win.results = {}
    win.searchActions = ["a1"]
    win.moduleDict = {"chan1": object(), "chan2": object()}
    win.count = 1
    win.time = time.time()
    win.thActions = types.SimpleNamespace(is_alive=lambda: False)
    win.CHANNELS = _KodiControlList(async_lag=async_lag)
    win.RESULTS = _KodiControlList(async_lag=False)
    win.LOADING = types.SimpleNamespace(setVisible=lambda *a: None)
    win.PROGRESS = types.SimpleNamespace(setVisible=lambda *a: None, setPercent=lambda *a: None)
    win.COUNT = types.SimpleNamespace(setText=lambda *a: None)
    win.NORESULTS = types.SimpleNamespace(setVisible=lambda *a: None)
    win.setFocusId = lambda *a: None
    win.makeItem = lambda url: xbmcgui.ListItem(url)
    monkeypatch.setattr(
        globalsearch.channeltools,
        "get_channel_parameters",
        lambda ch: {"title": f"Title_{ch}", "thumbnail": f"{ch}.png"},
    )
    return win


def test_globalsearch_timer_does_not_corrupt_channels_and_raise_index_error(monkeypatch):
    """Reproduces Android TV kodi.log RuntimeError: Index out of range at globalsearch.update."""
    win = _make_search_window_for_test(monkeypatch, mode="search", async_lag=False)
    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", lambda self, t=0: True)

    valid_it = Item(channel="chan1", title="Fall 2", action="findvideos", verified=1)
    win.update("chan1", [valid_it], [])
    assert win.results.get("valid") == 0
    assert len(win.channels) == 1

    # timer() observes percent==100 while futures are still draining into update()
    win.timer()

    late_it = Item(channel="chan2", title="Fall 2 (2026)", action="findvideos")
    # Must NOT raise RuntimeError: Index out of range
    win.update("chan2", [], [late_it])

    assert len(win.channels) == 2
    assert win.CHANNELS.size() == 2


def test_globalsearch_update_safe_when_controllist_has_async_lag(monkeypatch):
    """Ensure update() never relies on ControlList.getListItem() after reset()/addItems()."""
    win = _make_search_window_for_test(monkeypatch, mode="all", async_lag=True)

    it1 = Item(channel="chan1", title="Movie 1", action="findvideos")
    it2 = Item(channel="chan1", title="Movie 2", action="findvideos")

    win.update("chan1", [], [it1])
    win.update("chan1", [], [it2])

    assert len(win.channels) == 1
    assert win.channels[0].getProperty("results") == "2"


def test_launcher_show_once_persists_flag_before_wizard_and_prevents_reentry(monkeypatch):
    """showOnce() must set show_once=True before modal dialogs and not loop on empty settings.xml."""
    monkeypatch.setattr(config, "get_all_settings_addon", lambda: {})
    config.set_setting("show_once", False)

    ask_calls = []

    def _fake_ask(silent=False):
        # Flag must already be persisted while modal wizard is open (prevents concurrent re-entry)
        assert config.get_setting("show_once") is True
        ask_calls.append(silent)

    monkeypatch.setattr(xbmc_videolibrary, "ask_set_content", _fake_ask)

    launcher.showOnce()
    # Second invocation (e.g. concurrent widget/menu) must be a no-op
    if not config.get_setting("show_once"):
        launcher.showOnce()

    assert config.get_setting("show_once") is True
    assert len(ask_calls) <= 1

    # Now simulate non-empty settings.xml with show_once still False: ask_set_content runs once
    config.set_setting("show_once", False)
    monkeypatch.setattr(config, "get_all_settings_addon", lambda: {"tmdb_active": True})
    ask_calls.clear()
    launcher.showOnce()
    if not config.get_setting("show_once"):
        launcher.showOnce()

    assert config.get_setting("show_once") is True
    assert ask_calls == [False]


def test_xbmc_videolibrary_set_content_handles_missing_scraper_settings_xml(monkeypatch, tmp_path):
    """set_content() must not fail with error 80024 when Kodi 20-22 scraper settings.xml does not exist."""
    import json

    fake_rpc = json.dumps({
        "result": {
            "addons": [
                {"addonid": "metadata.themoviedb.org.python", "name": "TMDb Movies"},
            ]
        }
    })
    monkeypatch.setattr(xbmc, "executeJSONRPC", lambda *a, **kw: fake_rpc)
    monkeypatch.setattr(xbmc, "executebuiltin", lambda *a, **kw: None)

    executed_sql = []

    def _fake_sql(sql):
        executed_sql.append(sql)
        if sql.startswith("SELECT MAX(idPath)"):
            return 1, [(10,)]
        if sql.startswith("SELECT idPath, strPath"):
            return 1, [(5, str(tmp_path) + "/")]
        if sql.startswith("SELECT idPath FROM path"):
            return 0, []
        return 1, []

    monkeypatch.setattr(xbmc_videolibrary, "execute_sql_kodi", _fake_sql)
    monkeypatch.setattr(config, "get_setting", lambda k, *a, **kw: str(tmp_path) if k == "videolibrarypath" else "Film")
    monkeypatch.setattr(config, "translate_path", lambda p: str(tmp_path / "nonexistent_scraper_settings.xml") if "addon_data" in p else p)

    ok = xbmc_videolibrary.set_content("movie", silent=True, custom=False)

    assert ok is True
    assert any("INSERT INTO path" in s for s in executed_sql)


def test_updater_background_does_not_overwrite_local_build_when_hash_unknown(monkeypatch):
    """updater.check(background=True) must never wipe a local/UAT build with master.zip."""
    from platformcode import updater

    monkeypatch.setattr(config, "get_setting", lambda k, *a, **kw: True if k == "addon_update_enabled" else False)
    monkeypatch.setattr(updater, "loadCommits", lambda page=1: [{"sha": "deadbeef" * 5, "commit": {"tree": {"sha": "0000" * 10}}}])
    monkeypatch.setattr(updater.githash, "tree_hash", lambda d: types.SimpleNamespace(hexdigest=lambda: "1111" * 10))
    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", lambda self, t=0: True)

    zip_calls = []
    monkeypatch.setattr(updater, "updateFromZip", lambda *a, **kw: zip_calls.append(1) or "deadbeef")

    # Point trackingFile to a non-existent temp path
    monkeypatch.setattr(updater, "addonDir", str(config.get_data_path()))

    updated, reload_needed = updater.check(background=True)

    assert zip_calls == []
    assert updated is False
    assert reload_needed is False


def test_service_schedule_updater_and_settings_changed_handle_none_timer(monkeypatch):
    """Reproduces Android TV kodi.log TypeError when addon_update_timer or everyday_delay is None."""
    monkeypatch.setattr(service, "needsReload", False)
    monkeypatch.setattr(service, "updaterCheck", lambda: None)
    monkeypatch.setattr(service, "get_ua_list", lambda: None)
    monkeypatch.setattr(service.schedule, "clear", lambda *a, **kw: None)
    monkeypatch.setattr(config, "dev_mode", lambda: False)
    monkeypatch.setattr(config, "get_all_settings_addon", lambda: {"show_once": True, "addon_update_timer": 2})

    orig_get_setting = config.get_setting

    def _fake_get_setting(name, channel="", server="", default=None):
        if name in ("addon_update_timer", "everyday_delay"):
            return None
        if name == "update_wait" and channel == "videolibrary":
            return 0
        if name == "update" and channel == "videolibrary":
            return 2
        return orig_get_setting(name, channel=channel, server=server, default=default)

    monkeypatch.setattr(config, "get_setting", _fake_get_setting)

    mon = service.AddonMonitor()
    assert mon.updaterPeriod == 1

    # Trigger onSettingsChanged with addon_update_timer changing and everyday_delay=None
    mon.settings_pre = {"show_once": True, "addon_update_timer": None}
    mon.onSettingsChanged()
    assert mon.updaterPeriod == 1


def test_globalsearch_does_not_focus_empty_results(monkeypatch):
    """Reproduces 'Control 102 in window 13000 has been asked to focus, but it can't' when RESULTS is empty."""
    win = _make_search_window_for_test(monkeypatch, mode="search", async_lag=False)
    focus_calls = []
    win.setFocusId = lambda cid: focus_calls.append(cid)

    # First update adds 'valid' tab before any items exist in RESULTS
    win.update("chan1", [], [])

    assert globalsearch.RESULTS not in focus_calls


def test_news_get_newest_skips_channel_without_newest(monkeypatch):
    """news.get_newest must skip channels lacking callable newest() without logging AttributeError."""
    from specials import news

    fake_mod = types.SimpleNamespace(__name__="channels.altadefinizioneclick", __file__="altadefinizioneclick.py")
    errors = []
    monkeypatch.setattr(news.scrapertools, "safe_import", lambda pkg, ch: fake_mod)
    monkeypatch.setattr(news.logger, "error", lambda msg="", *a, **kw: errors.append(str(msg)))

    news.get_newest("altadefinizioneclick", "peliculas")
    assert errors == []


def test_news_novedades_closes_progress_in_finally_and_uses_wait_for_abort(monkeypatch):
    """news.novedades must always close DialogProgress (even with 0 active channels or errors) and use waitForAbort."""
    from specials import news

    created = []
    wait_calls = []

    class _TrackingProgress(xbmcgui.DialogProgress):
        def __init__(self):
            super().__init__()
            created.append(self)

    monkeypatch.setattr(xbmcgui, "DialogProgress", _TrackingProgress)
    monkeypatch.setattr(xbmc.Monitor, "waitForAbort", lambda self, t=0: (wait_calls.append(t), len(wait_calls) >= 2)[1])
    monkeypatch.setattr(news, "get_channels_list", lambda: ({"peliculas": []}, False))
    monkeypatch.setattr(news.platformtools, "dialog_ok", lambda *a, **kw: True)
    monkeypatch.setattr(news.config, "get_setting", lambda k, ch="", default=None: True if k == "multithread" else False)
    monkeypatch.setattr(
        news.config,
        "get_localized_string",
        lambda code: "%s/%s" if code in (60521, 60522) else ("%s" if code in (60520, 30994) else str(code)),
    )

    # Case 1: 0 active channels (else branch leaked DialogProgress before fix)
    news.novedades(Item(channel="news", extra="peliculas", category="Film"))
    assert len(created) == 1
    assert created[0].closed is True

    # Case 2: active channel + multithread wait uses waitForAbort instead of time.sleep
    created.clear()
    wait_calls.clear()
    monkeypatch.setattr(news, "get_channels_list", lambda: ({"peliculas": [("chan1", "Chan 1")]}, True))
    monkeypatch.setattr(news, "get_newest", lambda cid, cat: None)
    news.novedades(Item(channel="news", extra="peliculas", category="Film"))
    assert len(created) == 1
    assert created[0].closed is True
    assert len(wait_calls) >= 1


def test_tmdb_search_no_results_logs_debug_not_error(monkeypatch):
    """Tmdb.__search returning 0 results is normal and must log via debug, not flood kodi.log with ERROR."""
    from core import tmdb

    errors = []
    debugs = []
    monkeypatch.setattr(tmdb.Tmdb, "filling_dic_genres", classmethod(lambda cls, *a, **kw: None))
    monkeypatch.setattr(tmdb.Tmdb, "get_json", staticmethod(lambda url, cache=True: {"results": [], "total_results": 0, "total_pages": 0}))
    monkeypatch.setattr(tmdb.logger, "error", lambda msg="", *a, **kw: errors.append(str(msg)))
    monkeypatch.setattr(tmdb.logger, "debug", lambda msg="", *a, **kw: debugs.append(str(msg)))

    obj = tmdb.Tmdb(searched_text="Segreti di stato", search_type="tv", search_language="it")
    assert obj.results == []
    assert not any("gave no results" in e for e in errors)
    assert any("gave no results" in d for d in debugs)
