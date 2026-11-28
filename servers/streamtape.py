# -*- coding: utf-8 -*-
# --------------------------------------------------------
# Conector streamtape By Alfa development Group
# --------------------------------------------------------
from core import httptools, js_runtime
from platformcode import logger, config
from core.support import match
import sys

PY3 = False
if sys.version_info[0] >= 3: PY3 = True; unicode = str; unichr = chr; long = int


def test_video_exists(page_url):
    logger.debug("(page_url='%s')" % page_url)
    global data

    referer = {"Referer": page_url}

    page = httptools.downloadpage(page_url, headers=referer)
    data = page.data

    if "Video not found" in data or page.code >= 400 or 'Streamtape - Error' in data:
        return False, config.get_localized_string(70449) % 'Streamtape'

    return True, ""


def get_video_url(page_url, premium=False, user="", password="", video_password=""):
    logger.debug("url=" + page_url)
    video_urls = []
    matches = match(data, patron=r'innerHTML = ([^;]+)').matches
    if not matches:
        return video_urls
    find_url = matches[-1].replace('"', "'")
    logger.debug(find_url)
    try:
        possible_url = js_runtime.eval_js(find_url, timeout=5.0)
    except js_runtime.JSRuntimeError as exc:
        logger.error("Streamtape JS fallito: %s" % exc)
        return video_urls
    url = "https:" + str(possible_url)
    url = httptools.downloadpage(url, follow_redirects=False, only_headers=True).headers.get("location", "")
    if url:
        video_urls.append(['MP4 [Streamtape]', url])
    return video_urls


def get_filename(page_url):
    return httptools.downloadpage(page_url).data.split('<meta name="og:title" content="')[1].split('"')[0]
