# -*- coding: utf-8 -*-
"""Milestone 7 (C2-02) deterministic tests: modal UI traps, busy dialog cleanup & bounded isPlaying waits."""

import sys
import time
import xbmc


class _FakeAction:
    def __init__(self, action_id):
        self._id = action_id

    def getId(self):
        return self._id

    def __eq__(self, other):
        return self._id == other


class _EmptyListControl:
    def getSelectedItem(self):
        return None

    def getSelectedPosition(self):
        return -1

    def reset(self):
        pass

    def addItems(self, items):
        pass


class _DummyControl:
    def __init__(self):
        self.text = ""
        self.image = ""

    def setText(self, v):
        self.text = v

    def setImage(self, v):
        self.image = v

    def setVisible(self, v):
        pass


def test_globalsearch_onclick_closes_busy_on_none_selected_item(monkeypatch):
    """SearchWindow.onClick(RESULTS) must always close busydialognocancel even if getSelectedItem() is None."""
    from specials import globalsearch

    builtins = []
    monkeypatch.setattr(xbmc, "executebuiltin", lambda cmd: builtins.append(cmd))

    win = globalsearch.SearchWindow()
    win.CHANNELS = _EmptyListControl()
    win.RESULTS = _EmptyListControl()
    win.EPISODESLIST = _EmptyListControl()

    win.onClick(globalsearch.RESULTS)

    assert "ActivateWindow(busydialognocancel)" not in builtins or (
        builtins.count("ActivateWindow(busydialognocancel)")
        <= builtins.count("Dialog.Close(busydialognocancel)")
    ), f"busydialognocancel leaked open: {builtins}"


def test_globalsearch_close_always_closes_busy_and_window_on_thread_error(monkeypatch):
    """SearchWindow.Close() must close busydialognocancel and window even if thread.join() raises."""
    from specials import globalsearch

    builtins = []
    monkeypatch.setattr(xbmc, "executebuiltin", lambda cmd: builtins.append(cmd))

    class _ExplodingThread:
        def is_alive(self):
            return True

        def join(self, timeout=None):
            raise RuntimeError("join error")

    win = globalsearch.SearchWindow()
    win.exit = False
    win.search_threads = []
    closed = []
    win.close = lambda: closed.append(True)
    monkeypatch.setattr(globalsearch, "thread", _ExplodingThread())

    win.Close()

    assert closed == [True]
    assert builtins.count("ActivateWindow(busydialognocancel)") == builtins.count(
        "Dialog.Close(busydialognocancel)"
    )


def test_fake_video_exits_on_timeout_when_player_never_starts(monkeypatch):
    """platformtools.fakeVideo() must not loop forever when is_playing() remains False."""
    from platformcode import platformtools

    fake_clock = [0.0]

    class _StepMonitor:
        def __init__(self):
            self.waits = 0

        def waitForAbort(self, sec=0):
            self.waits += 1
            fake_clock[0] += max(0.2, float(sec or 0.2))
            if self.waits > 100:
                raise RuntimeError("Infinite loop detected in fakeVideo()")
            return False

        def abortRequested(self):
            return False

    stopped = []

    class _FakePlayer:
        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(sys, "argv", ["plugin://plugin.video.s4me/", "1", ""])
    monkeypatch.setattr(platformtools, "is_playing", lambda: False)
    monkeypatch.setattr(xbmc, "Monitor", _StepMonitor)
    monkeypatch.setattr(xbmc, "Player", _FakePlayer)
    monkeypatch.setattr(time, "monotonic", lambda: fake_clock[0])

    platformtools.fakeVideo()
    assert fake_clock[0] >= 5.0
    assert stopped == [True]


def test_infoplus_trailer_wait_exits_on_timeout_when_player_never_starts(monkeypatch):
    """infoplus.TrailerWindow.onClick() must exit wait loop on timeout if playback fails to start."""
    from platformcode import infoplus, platformtools

    fake_clock = [0.0]

    class _StepMonitor:
        def __init__(self):
            self.waits = 0

        def waitForAbort(self, sec=0):
            self.waits += 1
            fake_clock[0] += max(0.5, float(sec or 0.5))
            if self.waits > 50:
                raise RuntimeError("Infinite loop detected in TrailerWindow.onClick()")
            return False

        def abortRequested(self):
            return False

    class _NeverPlayingPlayer:
        def isPlaying(self):
            return False

    class _TrailerItem:
        def getProperty(self, k):
            return {"title": "Demo", "url": "https://youtu.be/abc"}.get(k, "")

    class _TrailerList:
        def getSelectedItem(self):
            return _TrailerItem()

        def getSelectedPosition(self):
            return 0

    closed = []
    modal_calls = []

    win = infoplus.TrailerWindow()
    win.ids = {}
    win.getFocusId = lambda: infoplus.TRAILERS
    win.getControl = lambda cid: _TrailerList()
    win.close = lambda: closed.append(True)

    monkeypatch.setattr(infoplus, "setFocus", lambda w: None)
    monkeypatch.setattr(infoplus, "modal", lambda: modal_calls.append(True))
    monkeypatch.setattr(platformtools, "play_video", lambda item: None)
    monkeypatch.setattr(xbmc, "Monitor", _StepMonitor)
    monkeypatch.setattr(xbmc, "Player", _NeverPlayingPlayer)
    monkeypatch.setattr(time, "monotonic", lambda: fake_clock[0])

    win.onClick(infoplus.TRAILERS)

    assert closed == [True]
    assert modal_calls == [True]
    assert fake_clock[0] >= 10.0


def test_trailertools_select_wait_exits_on_timeout_and_uses_monitor(monkeypatch):
    """specials/trailertools.py Select.onAction must bound player start wait and not use raw xbmc.sleep."""
    from core.item import Item
    from platformcode import platformtools
    from specials import trailertools

    fake_clock = [0.0]
    sleep_calls = []

    class _StepMonitor:
        def __init__(self):
            self.waits = 0

        def waitForAbort(self, sec=0):
            self.waits += 1
            fake_clock[0] += max(0.5, float(sec or 0.5))
            if self.waits > 50:
                raise RuntimeError("Infinite loop detected in trailertools.Select.onAction()")
            return False

        def abortRequested(self):
            return False

    class _NeverPlayingPlayer:
        def isPlaying(self):
            return False

    def _forbid_sleep(ms):
        sleep_calls.append(ms)
        if len(sleep_calls) > 20:
            raise RuntimeError("Infinite xbmc.sleep loop in trailertools.Select.onAction()")

    play_item = Item(channel="trailertools", action="play", server="youtube", url="https://youtu.be/xyz")

    class _SelItem:
        def getProperty(self, k):
            return play_item.tourl() if k == "item_copy" else ""

    class _CtrlList:
        def getSelectedItem(self):
            return _SelItem()

    modal_calls = []

    win = trailertools.Select(item=Item(windowed=False), itemlist=[], caption="Trailer")
    win.control_list = _CtrlList()
    win.getFocusId = lambda: 6
    win.close = lambda: None
    win.doModal = lambda: modal_calls.append(True)

    monkeypatch.setattr(trailertools, "window_select", [win], raising=False)
    monkeypatch.setattr(platformtools, "play_video", lambda item, force_direct=False: False)
    monkeypatch.setattr(xbmc, "Monitor", _StepMonitor)
    monkeypatch.setattr(xbmc, "Player", _NeverPlayingPlayer)
    monkeypatch.setattr(xbmc, "sleep", _forbid_sleep)
    monkeypatch.setattr(time, "monotonic", lambda: fake_clock[0])

    win.onAction(_FakeAction(7))

    assert sleep_calls == [], f"Raw xbmc.sleep should not be used: {sleep_calls}"
    assert modal_calls == [True]
    assert fake_clock[0] >= 10.0


def test_info_dialogs_back_action_closes_even_when_list_empty(monkeypatch):
    """BACKSPACE/EXIT must close InfoWindow, infoplus dialogs, and Register even when selected item is None."""
    from platformcode import infoplus, platformtools, xbmc_info_window

    # 1. InfoWindow
    iw = xbmc_info_window.InfoWindow()
    iw_closed = []
    iw.getFocusId = lambda: xbmc_info_window.SELECT
    iw.getControl = lambda cid: _EmptyListControl() if cid == xbmc_info_window.SELECT else _DummyControl()
    iw.close = lambda: iw_closed.append(True)
    iw.onAction(_FakeAction(xbmc_info_window.BACKSPACE))
    assert iw_closed == [True]

    # 2. infoplus.MainWindow
    monkeypatch.setattr(infoplus, "remove", lambda: None)
    monkeypatch.setattr(infoplus, "modal", lambda: None)
    mw = infoplus.MainWindow()
    mw_closed = []
    mw.getFocusId = lambda: infoplus.RECOMANDED
    mw.getControl = lambda cid: _EmptyListControl() if cid in (infoplus.RECOMANDED, infoplus.ACTORS, infoplus.CAST) else _DummyControl()
    mw.close = lambda: mw_closed.append(True)
    mw.onAction(_FakeAction(infoplus.BACKSPACE))
    assert mw_closed == [True]

    # 3. infoplus.SearchWindow
    sw = infoplus.SearchWindow()
    sw_closed = []
    sw.getFocusId = lambda: infoplus.RECOMANDED
    sw.getControl = lambda cid: _EmptyListControl() if cid == infoplus.RECOMANDED else _DummyControl()
    sw.close = lambda: sw_closed.append(True)
    sw.onAction(_FakeAction(infoplus.BACKSPACE))
    assert sw_closed == [True]

    # 4. infoplus.TrailerWindow
    tw = infoplus.TrailerWindow()
    tw_closed = []
    tw.getFocusId = lambda: infoplus.TRAILERS
    tw.getControl = lambda cid: _EmptyListControl() if cid == infoplus.TRAILERS else _DummyControl()
    tw.close = lambda: tw_closed.append(True)
    tw.onAction(_FakeAction(infoplus.BACKSPACE))
    assert tw_closed == [True]

    # 5. platformtools.dialog_register -> Register must implement onAction and close on Back (92)
    reg_closed = []
    captured_cls = []

    orig_wxd = platformtools.xbmcgui.WindowXMLDialog

    class _CapturingDialog(orig_wxd):
        def doModal(self):
            captured_cls.append(self)
            self.onAction(_FakeAction(92))

        def close(self):
            reg_closed.append(True)

    monkeypatch.setattr(platformtools.xbmcgui, "WindowXMLDialog", _CapturingDialog)
    platformtools.dialog_register("Login", user=True)
    assert reg_closed == [True]
