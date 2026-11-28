# -*- coding: utf-8 -*-
# --------------------------------------------------------------------------------
# Logger (kodi)
# --------------------------------------------------------------------------------
from __future__ import unicode_literals
import inspect, os, re, sys, xbmc
from platformcode import config


_SENSITIVE_HEADER_LINE_RE = re.compile(
    r"(?im)(\b(?:Authorization|Proxy-Authorization|Cookie|Set-Cookie|Px-Token|X-Api-Key)\b\s*:\s*)([^\r\n]+)"
)
_BEARER_TOKEN_RE = re.compile(r"(?i)\b(Bearer)\s+[A-Za-z0-9\-._~+/]+=*")
_SENSITIVE_KV_RE = re.compile(
    r"(?i)([?&;,\s])(api_key|apikey|token|access_token|password|passwd|secret)=([^&\s\r\n\"']+)"
)


def sanitize_log_text(text):
    """Redact cookies, auth headers, bearer tokens and secret query params before log export."""
    if not text:
        return ""
    cleaned = _SENSITIVE_HEADER_LINE_RE.sub(r"\1[REDACTED]", str(text))
    cleaned = _BEARER_TOKEN_RE.sub(r"\1 [REDACTED]", cleaned)
    cleaned = _SENSITIVE_KV_RE.sub(r"\1\2=[REDACTED]", cleaned)
    return cleaned

# for test suite
try:
    xbmc.KodiStub()
    testMode = True
    record = False
    recordedLog = ''
except Exception:
    testMode = False
LOG_FORMAT = '{addname}[{filename}.{function}:{line}]{sep} {message}'
DEBUG_ENABLED = config.get_setting("debug")
DEF_LEVEL = xbmc.LOGINFO if sys.version_info[0] >= 3 else xbmc.LOGNOTICE


def info(*args):
    log(*args)


def debug(*args):
    if DEBUG_ENABLED:
        log(*args)


def error(*args):
    log("######## ERROR #########", level=xbmc.LOGERROR)
    log(*args, level=xbmc.LOGERROR)


def log(*args, **kwargs):
    msg = ''
    for arg in args: msg += ' ' + str(arg)
    if testMode and record:
        global recordedLog
        recordedLog += msg + '\n'
        return
    frame = inspect.currentframe().f_back.f_back
    filename = frame.f_code.co_filename
    filename = os.path.basename(filename).split('.')[0]
    xbmc.log(LOG_FORMAT.format(addname=config.PLUGIN_NAME,
                              filename=filename,
                              line=frame.f_lineno,
                              sep=':' if msg else '',
                              function=frame.f_code.co_name,
                              message=msg), kwargs.get('level', DEF_LEVEL))


class WebErrorException(Exception):
    def __init__(self, url, channel, *args, **kwargs):
        self.url = url
        self.channel = channel
        Exception.__init__(self, *args, **kwargs)


class ChannelScraperException(Exception):
    pass