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
