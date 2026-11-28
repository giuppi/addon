# -*- coding: utf-8 -*-
"""Minimal headless Kodi module stubs for offline pytest unit tests."""

import os
import shutil
import sys
import tempfile
import types


_DEFAULT_SETTINGS = {
    "chrome_ua_version": "120.0.6099.225",
    "httptools_timeout": "5",
    "debug": "false",
    "resolver_dns": "false",
    "resolver_dns_provider": "Cloudflare",
    "folder_movies": "Film",
    "folder_tvshows": "Serie TV",
    "videolibrarypath": "special://profile/videolibrary",
    "downloadpath": "special://profile/downloads",
    "downloadlistpath": "special://profile/downloads/list",
    "settings_path": "special://profile/settings_channels",
    "thread_number": "0",
    "info_language": "4",
    "update": "1",
    "update_wait": "0",
    "everyday_delay": "1",
    "addon_update_timer": "1",
    "addon_update_enabled": "false",
    "player_mode": "0",
    "resume_menu": "0",
    "mark_as_watched": "false",
    "trakt_sync": "false",
}


class _Monitor:
    def __init__(self):
        self._aborted = False

    def abortRequested(self):
        return self._aborted

    def waitForAbort(self, timeout=0):
        return self._aborted

    def onSettingsChanged(self):
        pass

    def onScreensaverActivated(self):
        pass

    def onScreensaverDeactivated(self):
        pass


class _Player:
    def isPlaying(self):
        return False

    def stop(self):
        pass


class _Addon:
    def __init__(self, id="plugin.video.s4me", repo_root=None, profile_dir=None, settings=None):
        self._id = id
        self._repo_root = repo_root or os.getcwd()
        self._profile_dir = profile_dir or tempfile.mkdtemp(prefix="s4me_test_profile_")
        self._settings = dict(_DEFAULT_SETTINGS)
        if settings:
            self._settings.update(settings)

    def getAddonInfo(self, key):
        mapping = {
            "id": self._id,
            "name": "Stream4Me",
            "version": "1.0.0-test",
            "Path": self._repo_root,
            "path": self._repo_root,
            "Profile": self._profile_dir,
            "profile": self._profile_dir,
            "icon": "",
            "fanart": "",
        }
        return mapping.get(key, "")

    def getSetting(self, key):
        return str(self._settings.get(key, ""))

    def setSetting(self, key, value):
        self._settings[key] = str(value)

    def getLocalizedString(self, code):
        return str(code)


class _Dialog:
    def ok(self, *args, **kwargs):
        return True

    def yesno(self, *args, **kwargs):
        return False

    def select(self, *args, **kwargs):
        return -1

    def multiselect(self, *args, **kwargs):
        return None

    def notification(self, *args, **kwargs):
        pass

    def input(self, *args, **kwargs):
        return ""

    def numeric(self, *args, **kwargs):
        return ""

    def browse(self, *args, **kwargs):
        return ""

    def textviewer(self, *args, **kwargs):
        pass


class _DialogProgress:
    def __init__(self):
        self.closed = False
        self.canceled = False

    def create(self, *args, **kwargs):
        self.closed = False

    def update(self, *args, **kwargs):
        pass

    def iscanceled(self):
        return self.canceled

    def close(self):
        self.closed = True


class _DialogProgressBG(_DialogProgress):
    def isFinished(self):
        return self.closed


class _ListItem:
    def __init__(self, label="", label2="", path="", offscreen=False):
        self.label = label
        self.label2 = label2
        self.path = path
        self.properties = {}
        self.art = {}
        self.info = {}

    def setInfo(self, type, infoLabels):
        self.info[type] = dict(infoLabels)

    def setArt(self, values):
        self.art.update(values)

    def setProperty(self, key, value):
        self.properties[key] = value

    def getProperty(self, key):
        return self.properties.get(key, "")

    def getLabel(self):
        return self.label

    def setProperties(self, values):
        self.properties.update(values)

    def addContextMenuItems(self, items, replaceItems=False):
        pass


class _VfsFile:
    def __init__(self, path, mode="r"):
        self._f = open(path, mode)

    def read(self, numBytes=0):
        return self._f.read(numBytes) if numBytes else self._f.read()

    def write(self, buffer):
        return self._f.write(buffer)

    def size(self):
        pos = self._f.tell()
        self._f.seek(0, os.SEEK_END)
        sz = self._f.tell()
        self._f.seek(pos)
        return sz

    def close(self):
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def _make_translate_path(home_dir, profile_dir, temp_dir):
    def translatePath(path):
        if not isinstance(path, str):
            return path
        if path.startswith("special://profile/"):
            rel = path[len("special://profile/"):]
            return os.path.join(profile_dir, rel)
        if path == "special://profile":
            return profile_dir
        if path.startswith("special://userdata/"):
            rel = path[len("special://userdata/"):]
            return os.path.join(profile_dir, rel)
        if path == "special://userdata":
            return profile_dir
        if path.startswith("special://temp/"):
            rel = path[len("special://temp/"):]
            return os.path.join(temp_dir, rel)
        if path == "special://temp":
            return temp_dir
        if path.startswith("special://home/"):
            rel = path[len("special://home/"):]
            return os.path.join(home_dir, rel)
        if path == "special://home":
            return home_dir
        return path

    return translatePath


def build_kodi_stubs(repo_root=None, base_tmp_dir=None, settings=None):
    """Build and return dict of stub modules {name: module} for sys.modules."""
    repo_root = repo_root or os.getcwd()
    tmp_root = base_tmp_dir or tempfile.mkdtemp(prefix="s4me_kodi_stub_")
    home_dir = os.path.join(tmp_root, "home")
    profile_dir = os.path.join(tmp_root, "profile")
    temp_dir = os.path.join(tmp_root, "temp")
    for d in (home_dir, profile_dir, temp_dir, os.path.join(profile_dir, "Database")):
        os.makedirs(d, exist_ok=True)
    settings_xml = os.path.join(profile_dir, "settings.xml")
    if not os.path.exists(settings_xml):
        with open(settings_xml, "w", encoding="utf-8") as fh:
            fh.write('<settings version="2">\n</settings>\n')

    translate_path = _make_translate_path(home_dir, profile_dir, temp_dir)
    addon_singleton = _Addon(
        id="plugin.video.s4me",
        repo_root=repo_root,
        profile_dir=profile_dir,
        settings=settings,
    )

    # xbmc
    xbmc = types.ModuleType("xbmc")
    xbmc.LOGDEBUG = 0
    xbmc.LOGINFO = 1
    xbmc.LOGNOTICE = 2
    xbmc.LOGWARNING = 3
    xbmc.LOGERROR = 4
    xbmc.LOGSEVERE = 5
    xbmc.LOGFATAL = 6
    xbmc.LOGNONE = 7
    xbmc.PLAYLIST_VIDEO = 1
    xbmc.PLAYLIST_MUSIC = 0
    xbmc.PLAYER_CORE_AUTO = 0
    xbmc.KodiStub = lambda: True
    xbmc.logs = []
    xbmc.log = lambda msg, level=1: xbmc.logs.append((level, msg))
    xbmc.translatePath = translate_path
    xbmc.validatePath = lambda p: p
    xbmc.makeLegalFilename = lambda p: p
    xbmc.getInfoLabel = lambda label: "21.0" if label == "System.BuildVersion" else ""
    xbmc.getCondVisibility = lambda cond: False
    xbmc.executebuiltin = lambda cmd: None
    xbmc.executeJSONRPC = lambda js: "{}"
    xbmc.getSkinDir = lambda: "skin.estuary"
    xbmc.getIPAddress = lambda: "127.0.0.1"
    xbmc.sleep = lambda ms: None
    xbmc.Monitor = _Monitor
    xbmc.Player = _Player

    # xbmcaddon
    xbmcaddon = types.ModuleType("xbmcaddon")
    xbmcaddon.Addon = lambda id=None: addon_singleton

    # xbmcgui
    xbmcgui = types.ModuleType("xbmcgui")
    xbmcgui.NOTIFICATION_INFO = "info"
    xbmcgui.NOTIFICATION_WARNING = "warning"
    xbmcgui.NOTIFICATION_ERROR = "error"
    xbmcgui.ACTION_STOP = 13
    xbmcgui.ACTION_BACKSPACE = 92
    xbmcgui.ACTION_PREVIOUS_MENU = 10
    xbmcgui.ACTION_NAV_BACK = 92
    xbmcgui.getCurrentWindowId = lambda: 10025
    xbmcgui.Dialog = _Dialog
    xbmcgui.DialogProgress = _DialogProgress
    xbmcgui.DialogProgressBG = _DialogProgressBG
    xbmcgui.ListItem = _ListItem
    xbmcgui.Window = type("Window", (), {"__init__": lambda self, *a, **kw: None})
    xbmcgui.WindowDialog = type("WindowDialog", (), {"__init__": lambda self, *a, **kw: None})
    xbmcgui.WindowXML = type("WindowXML", (), {"__init__": lambda self, *a, **kw: None})
    xbmcgui.WindowXMLDialog = type("WindowXMLDialog", (), {"__init__": lambda self, *a, **kw: None})

    # xbmcplugin
    xbmcplugin = types.ModuleType("xbmcplugin")
    xbmcplugin.SORT_METHOD_NONE = 0
    xbmcplugin.SORT_METHOD_LABEL = 1
    xbmcplugin.addDirectoryItem = lambda *a, **kw: True
    xbmcplugin.addDirectoryItems = lambda *a, **kw: True
    xbmcplugin.endOfDirectory = lambda *a, **kw: None
    xbmcplugin.setResolvedUrl = lambda *a, **kw: None
    xbmcplugin.setContent = lambda *a, **kw: None
    xbmcplugin.addSortMethod = lambda *a, **kw: None
    xbmcplugin.setPluginCategory = lambda *a, **kw: None

    # xbmcvfs
    xbmcvfs = types.ModuleType("xbmcvfs")
    xbmcvfs.translatePath = translate_path
    xbmcvfs.validatePath = lambda p: p
    xbmcvfs.makeLegalFilename = lambda p: p
    xbmcvfs.exists = os.path.exists
    xbmcvfs.mkdir = lambda p: os.mkdir(p) if not os.path.exists(p) else True
    xbmcvfs.mkdirs = lambda p: os.makedirs(p, exist_ok=True) or True
    xbmcvfs.rmdir = lambda p, force=False: shutil.rmtree(p) if force else os.rmdir(p)
    xbmcvfs.delete = os.remove
    xbmcvfs.copy = lambda src, dst: shutil.copy2(src, dst) or True
    xbmcvfs.rename = lambda src, dst: os.rename(src, dst) or True
    xbmcvfs.listdir = lambda p: ([d for d in os.listdir(p) if os.path.isdir(os.path.join(p, d))],
                                 [f for f in os.listdir(p) if os.path.isfile(os.path.join(p, f))])
    xbmcvfs.File = _VfsFile

    return {
        "xbmc": xbmc,
        "xbmcaddon": xbmcaddon,
        "xbmcgui": xbmcgui,
        "xbmcplugin": xbmcplugin,
        "xbmcvfs": xbmcvfs,
    }


def install_kodi_stubs(repo_root=None, base_tmp_dir=None, settings=None, force=False):
    """Register Kodi stubs in sys.modules if not already present (or if force=True)."""
    stubs = build_kodi_stubs(repo_root=repo_root, base_tmp_dir=base_tmp_dir, settings=settings)
    for name, mod in stubs.items():
        if force or name not in sys.modules:
            sys.modules[name] = mod
    return stubs
