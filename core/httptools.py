# -*- coding: utf-8 -*-
# --------------------------------------------------------------------------------
# httptools
# Based on code from https://github.com/alfa-addon/
# --------------------------------------------------------------------------------

try:
    import urllib.request as urllib
    import urllib.parse as urlparse
    import http.cookiejar as cookielib
except ImportError:
    import urllib, urlparse, cookielib

from collections import deque
from contextlib import contextmanager
import os, time, json
from threading import Lock, get_ident, local
from core.jsontools import to_utf8
from platformcode import config, logger
from core import scrapertools

# Get the addon version
__version = config.get_addon_version()

cookies_lock = Lock()

cj = cookielib.MozillaCookieJar()
cookies_file = os.path.join(config.get_data_path(), "cookies.dat")

# Headers by default, if nothing is specified
default_headers = dict()
_chrome_ua = config.get_setting("chrome_ua_version", default="120.0.0.0") or "120.0.0.0"
default_headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s.0.0.0 Safari/537.36" % str(_chrome_ua).split(".")[0]
default_headers["Accept"] = "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8"
default_headers["Accept-Language"] = "it-IT,it;q=0.8,en-US;q=0.5,en;q=0.3"
default_headers["Accept-Charset"] = "UTF-8"
default_headers["Accept-Encoding"] = "gzip"

cf_proxy_list = [{'url': 'quiet-base-584a.ifewfijdqwji.workers.dev', 'token': 'c48912u84u0238u82'},
                 {'url': 'jfhofuhueshfuh.fmegvvon.workers.dev', 'token': 'h8fes78f4378hj9ufj'},
                 {'url': 'u88929j98eijdjskfkls.lcbtcnob.workers.dev', 'token': 'nfdvsjnsd73ns82'}]

# direct IP access for some hosts
directIP = {
    'akki.monster': '31.220.1.77',
    'akvi.club': '31.220.1.77',
    'akvi.icu': '31.220.1.77',
    'akvideo.stream': '31.220.1.77',
    'vcrypt.net': '31.220.1.77',
    'vcrypt.pw': '31.220.1.77',
    # 'vidtome.host': '94.75.219.1',
    'nored.icu': '31.220.1.77',
    'wstream.icu': '31.220.1.77',
    'wstream.video': '31.220.1.77',
    'krask.xyz': '31.220.1.77',
}

# Network safety defaults (timeout tuple, max redirects, per-domain circuit breaker)
_DEFAULT_TIMEOUT_SECONDS = 5
_MIN_TIMEOUT_SECONDS = 1
_DEFAULT_CONNECT_CAP_SECONDS = 5
HTTPTOOLS_DEFAULT_MAX_REDIRECTS = 5
HTTPTOOLS_CB_FAILURE_THRESHOLD = 3
HTTPTOOLS_CB_WINDOW_SECONDS = 60.0
HTTPTOOLS_CB_COOLDOWN_SECONDS = 120.0


def _clamp_timeout_seconds(value, default=_DEFAULT_TIMEOUT_SECONDS):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num <= 0:
        return default
    val = max(float(_MIN_TIMEOUT_SECONDS), num)
    return int(val) if val.is_integer() else val


_thread_timeout = local()


@contextmanager
def scoped_timeout(timeout):
    """Apply a thread-local default timeout override without mutating global settings."""
    prev = getattr(_thread_timeout, 'value', None)
    _thread_timeout.value = timeout
    try:
        yield
    finally:
        if prev is None:
            try:
                delattr(_thread_timeout, 'value')
            except AttributeError:
                pass
        else:
            _thread_timeout.value = prev


def _normalize_timeout(timeout):
    thread_override = getattr(_thread_timeout, 'value', None)
    base_default = _clamp_timeout_seconds(
        thread_override if thread_override is not None else HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT,
        _DEFAULT_TIMEOUT_SECONDS,
    )
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        connect = _clamp_timeout_seconds(timeout[0], min(base_default, _DEFAULT_CONNECT_CAP_SECONDS))
        read = _clamp_timeout_seconds(timeout[1], base_default)
        return (connect, read)
    read = _clamp_timeout_seconds(timeout, base_default)
    connect = min(read, _DEFAULT_CONNECT_CAP_SECONDS) if read > _DEFAULT_CONNECT_CAP_SECONDS else read
    return (connect, read)


def _normalize_max_redirects(value):
    if value is None:
        return HTTPTOOLS_DEFAULT_MAX_REDIRECTS
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return HTTPTOOLS_DEFAULT_MAX_REDIRECTS


class _DomainCircuitBreaker:
    """Thread-safe per-(host, service_type) circuit breaker (CLOSED -> OPEN -> HALF-OPEN)."""

    def __init__(self, failure_threshold=HTTPTOOLS_CB_FAILURE_THRESHOLD,
                 window_seconds=HTTPTOOLS_CB_WINDOW_SECONDS,
                 cooldown_seconds=HTTPTOOLS_CB_COOLDOWN_SECONDS):
        self.failure_threshold = failure_threshold
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self._lock = Lock()
        self._states = {}

    def allow_request(self, key, cooldown=None):
        effective_cooldown = self.cooldown_seconds if cooldown is None else max(0.0, float(cooldown))
        now = time.monotonic()
        with self._lock:
            state = self._states.get(key)
            if state is None:
                return True, False
            opened_at = state['opened_at']
            if opened_at is None:
                return True, False
            if (now - opened_at) < effective_cooldown:
                return False, False
            if state['half_open_in_flight']:
                return False, False
            state['half_open_in_flight'] = True
            return True, True

    def record_success(self, key):
        with self._lock:
            self._states.pop(key, None)

    def record_failure(self, key, is_probe=False):
        now = time.monotonic()
        with self._lock:
            state = self._states.get(key)
            if state is None:
                state = {'failures': deque(), 'opened_at': None, 'half_open_in_flight': False}
                self._states[key] = state
            if is_probe or state['opened_at'] is not None:
                state['opened_at'] = now
                state['half_open_in_flight'] = False
                state['failures'].clear()
                return
            cutoff = now - self.window_seconds
            failures = state['failures']
            while failures and failures[0] < cutoff:
                failures.popleft()
            failures.append(now)
            if len(failures) >= self.failure_threshold:
                state['opened_at'] = now
                state['half_open_in_flight'] = False
                failures.clear()

    def release_probe(self, key):
        with self._lock:
            state = self._states.get(key)
            if state is not None:
                state['half_open_in_flight'] = False

    def reset(self, host=None):
        with self._lock:
            if host is None:
                self._states.clear()
                return
            target = host.lower()
            for k in [k for k in self._states if k[0] == target]:
                self._states.pop(k, None)


_circuit_breaker = _DomainCircuitBreaker()


def reset_circuit_breaker(host=None):
    _circuit_breaker.reset(host=host)


# Maximum wait time for downloadpage, if nothing is specified
HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT = _clamp_timeout_seconds(
    config.get_setting('httptools_timeout', default=_DEFAULT_TIMEOUT_SECONDS),
    _DEFAULT_TIMEOUT_SECONDS,
)

# Random use of User-Agents, if nad is not specified
HTTPTOOLS_DEFAULT_RANDOM_HEADERS = False


def get_user_agent():
    # Returns the global user agent to be used when necessary for the url.
    return default_headers["User-Agent"]

def get_url_headers(url, forced=False):
    domain = urlparse.urlparse(url)[1]
    sub_dom = scrapertools.find_single_match(domain, r'\.(.*?\.\w+)')
    if sub_dom and not 'google' in url:
        domain = sub_dom
    domain_cookies = cj._cookies.get("." + domain, {}).get("/", {})

    if "|" in url or not "cf_clearance" in domain_cookies:
        if not forced:
            return url

    headers = dict()
    headers["User-Agent"] = default_headers["User-Agent"]
    headers["Cookie"] = "; ".join(["%s=%s" % (c.name, c.value) for c in domain_cookies.values()])

    return url + "|" + "&".join(["%s=%s" % (h, urllib.quote(headers[h])) for h in headers])

def set_cookies(dict_cookie, clear=True, alfa_s=False):
    """
    View a specific cookie in cookies.dat
    @param dict_cookie: dictionary where the cookie parameters are obtained
        The dict must contain:
        name: cookie name
        value: its value / content
        domain: domain to which the cookie points
        optional:
        expires: life time in seconds, if not used add 1 day (86400s)
    @type dict_cookie: dict

    @param clear: True = delete cookies from the domain, before adding the new one (necessary for cloudproxy, cp)
                  False = disabled by default, just update the cookie
    @type clear: bool
    """

    # The cookie will be given a default day of life
    expires_plus = dict_cookie.get('expires', 86400)
    ts = int(time.time())
    expires = ts + expires_plus

    name = dict_cookie.get('name', '')
    value = dict_cookie.get('value', '')
    domain = dict_cookie.get('domain', '')

    # We delete existing cookies in that domain (cp)
    if clear:
        try:
            cj.clear(domain)
        except Exception:
            pass

    ck = cookielib.Cookie(version=0, name=name, value=value, port=None,
                    port_specified=False, domain=domain,
                    domain_specified=False, domain_initial_dot=False,
                    path='/', path_specified=True, secure=False,
                    expires=expires, discard=True, comment=None, comment_url=None,
                    rest={'HttpOnly': None}, rfc2109=False)

    cj.set_cookie(ck)
    save_cookies()

def load_cookies(alfa_s=False):
    with cookies_lock:
        if os.path.isfile(cookies_file):
            if not alfa_s:
                logger.info("Reading cookies file")
            try:
                cj.load(cookies_file, ignore_discard=True)
            except Exception:
                if not alfa_s:
                    logger.info("The cookie file exists but is illegible, it is deleted")
                os.remove(cookies_file)


load_cookies()


def save_cookies(alfa_s=False):
    with cookies_lock:
        if not alfa_s:
            logger.debug("Saving cookies...")
        tmp_path = "%s.%d.%d.tmp" % (cookies_file, os.getpid(), get_ident())
        try:
            parent = os.path.dirname(cookies_file)
            if parent and not os.path.exists(parent):
                os.makedirs(parent, exist_ok=True)
            cj.save(tmp_path, ignore_discard=True)
            os.replace(tmp_path, cookies_file)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except Exception:
                pass
            raise


def random_useragent():
    """
    Based on code from https://github.com/theriley106/RandomHeaders
    Python Method that generates fake user agents with a locally saved DB (.csv file).
    This is useful for webscraping, and testing programs that identify devices based on the user agent.
    """

    import random

    UserAgentPath = os.path.join(config.get_runtime_path(), 'tools', 'UserAgent.csv')
    if os.path.exists(UserAgentPath):
        with open(UserAgentPath, encoding='utf-8', errors='replace') as f:
            UserAgentIem = random.choice(list(f)).strip()
        if UserAgentIem:
            return UserAgentIem

    return default_headers["User-Agent"]


def show_infobox(info_dict):
    logger.debug()
    from textwrap import wrap

    box_items_kodi = {'r_up_corner': u'\u250c',
                      'l_up_corner': u'\u2510',
                      'center': u'\u2502',
                      'r_center': u'\u251c',
                      'l_center': u'\u2524',
                      'fill': u'\u2500',
                      'r_dn_corner': u'\u2514',
                      'l_dn_corner': u'\u2518',
                      }

    box_items = {'r_up_corner': '+',
                 'l_up_corner': '+',
                 'center': '|',
                 'r_center': '+',
                 'l_center': '+',
                 'fill': '-',
                 'r_dn_corner': '+',
                 'l_dn_corner': '+',
                 }



    width = 100
    version = '%s: %s' % (config.get_localized_string(20000), __version)
    if config.is_xbmc():
        box = box_items_kodi
    else:
        box = box_items

    logger.debug('%s%s%s' % (box['r_up_corner'], box['fill'] * width, box['l_up_corner']))
    logger.debug('%s%s%s' % (box['center'], version.center(width), box['center']))
    logger.debug('%s%s%s' % (box['r_center'], box['fill'] * width, box['l_center']))

    count = 0
    for key, value in info_dict:
        count += 1
        text = '%s: %s' % (key, value)

        if len(text) > (width - 2):
            text = wrap(text, width)
        else:
            text = text.ljust(width, ' ')
        if isinstance(text, list):
            for line in text:
                if len(line) < width:
                    line = line.ljust(width, ' ')
                logger.debug('%s%s%s' % (box['center'], line, box['center']))
        else:
            logger.debug('%s%s%s' % (box['center'], text, box['center']))
        if count < len(info_dict):
            logger.debug('%s%s%s' % (box['r_center'], box['fill'] * width, box['l_center']))
        else:
            logger.debug('%s%s%s' % (box['r_dn_corner'], box['fill'] * width, box['l_dn_corner']))
    return



def _build_error_response(url, error='', code=0, elapsed=0.0):
    response = {
        'success': False,
        'code': code,
        'error': error,
        'url': url,
        'data': '',
        'json': {},
        'headers': {},
        'cookies': cookielib.CookieJar(),
        'time': elapsed,
    }
    return type('HTTPResponse', (), response)


def downloadpage(url, **opt):
    # logger.info()
    """
       Open a url and return the data obtained

        @param url: url to open.
        @type url: str
        @param post: If it contains any value, it is sent by POST.
        @type post: str
        @param headers: Headers for the request, if it contains nothing the default headers will be used.
        @type headers: dict, list
        @param timeout: Timeout for the request.
        @type timeout: int
        @param follow_redirects: Indicates if redirects are to be followed.
        @type follow_redirects: bool
        @param cookies: Indicates whether cookies are to be used.
        @type cookies: bool
        @param replace_headers: If True, headers passed by the "headers" parameter will completely replace the default headers.
                                If False, the headers passed by the "headers" parameter will modify the headers by default.
        @type replace_headers: bool
        @param add_referer: Indicates whether to add the "Referer" header using the domain of the url as a value.
        @type add_referer: bool
        @param only_headers: If True, only headers will be downloaded, omitting the content of the url.
        @type only_headers: bool
        @param random_headers: If True, use the method of selecting random headers.
        @type random_headers: bool
        @param ignore_response_code: If True, ignore the method for WebErrorException for error like 404 error in veseriesonline, but it is a functional data
        @type ignore_response_code: bool
        @return: Result of the petition
        @rtype: HTTPResponse
        @param use_requests: Use requests.session()
        @type: bool

                Parameter Type Description
                -------------------------------------------------- -------------------------------------------------- ------------
                HTTPResponse.success: bool True: Request successful | False: Error when making the request
                HTTPResponse.code: int Server response code or error code if an error occurs
                HTTPResponse.error: str Description of the error in case of an error
                HTTPResponse.headers: dict Dictionary with server response headers
                HTTPResponse.data: str Response obtained from server
                HTTPResponse.json: dict Response obtained from the server in json format
                HTTPResponse.time: float Time taken to make the request

        """
    url = scrapertools.unescape(url)
    parse = urlparse.urlparse(url)
    domain = parse.netloc

    if opt.get('cloudscraper'):
        from core import js_runtime, resolverdns
        resolverdns.install_dns_override()
        session = js_runtime.create_cloudscraper_session()
    else:
        from lib import requests
        session = requests.session()

        if not opt.get('use_requests', False):
            from core import resolverdns
            session.mount('https://', resolverdns.CipherSuiteAdapter(domain=domain, override_dns=config.get_setting('resolver_dns')))

    req_headers = default_headers.copy()

    # Headers passed as parameters
    if opt.get('headers', None) is not None:
        opt['headers'] = dict(opt['headers'])
        if not opt.get('replace_headers', False):
            req_headers.update(opt['headers'])
        else:
            req_headers = opt['headers']

    if domain in directIP.keys() and not opt.get('disable_directIP', False):
        req_headers['Host'] = domain
        url = urlparse.urlunparse(parse._replace(netloc=directIP.get(domain)))

    if opt.get('random_headers', False) or HTTPTOOLS_DEFAULT_RANDOM_HEADERS:
        req_headers['User-Agent'] = random_useragent()
    url = urllib.quote(url, safe="%/:=&?~#+!$,;'@()*[]")

    opt['url_save'] = url
    opt['post_save'] = opt.get('post', None)

    response = {}
    info_dict = []
    payload = dict()
    files = {}
    file_name = ''

    session.verify = opt.get('verify', True)

    if opt.get('cookies', True):
        session.cookies = cj
    session.headers.update(req_headers)

    proxy_data = {'dict': {}}

    inicio = time.time()

    opt['timeout'] = _normalize_timeout(opt.get('timeout', None))
    max_redirects = _normalize_max_redirects(opt.get('max_redirects', HTTPTOOLS_DEFAULT_MAX_REDIRECTS))

    if len(url) == 0:
        return _build_error_response(url='', error='E_URL_EMPTY: empty url', code=0, elapsed=0.0)

    use_cb = opt.get('circuit_breaker', True) and bool(domain)
    cb_key = (domain.lower(), opt.get('service_type', 'http')) if use_cb else None
    cb_cooldown = opt.get('cb_cooldown', None)
    is_probe = False
    cb_recorded = False
    if cb_key is not None:
        allowed, is_probe = _circuit_breaker.allow_request(cb_key, cooldown=cb_cooldown)
        if not allowed:
            return _build_error_response(
                url=url,
                error='E_CIRCUIT_OPEN: circuit open for %s' % domain,
                code=0,
                elapsed=0.0,
            )

    session.max_redirects = max_redirects
    opened_file = None

    try:
        try:
            if opt.get('post', None) is not None or opt.get('file', None) is not None:
                if opt.get('post', None) is not None:
                    # Convert string post in dict
                    try:
                        json.loads(opt['post'])
                        payload = opt['post']
                    except Exception:
                        if not isinstance(opt['post'], dict):
                            post = urlparse.parse_qs(opt['post'], keep_blank_values=1)
                            payload = dict()

                            for key, value in post.items():
                                try:
                                    payload[key] = value[0]
                                except Exception:
                                    payload[key] = ''
                        else:
                            payload = opt['post']

                # Verify 'file' and 'file_name' options to upload a buffer or file
                if opt.get('file', None) is not None:
                    if os.path.isfile(opt['file']):
                        if opt.get('file_name', None) is None:
                            path_file, opt['file_name'] = os.path.split(opt['file'])
                        opened_file = open(opt['file'], 'rb')
                        files = {'file': (opt['file_name'], opened_file)}
                        file_name = opt['file']
                    else:
                        files = {'file': (opt.get('file_name', 'Default'), opt['file'])}
                        file_name = opt.get('file_name', 'Default') + ', Buffer de memoria'

                info_dict = fill_fields_pre(url, opt, proxy_data, file_name)
                if opt.get('only_headers', False):
                    # Makes the request with HEAD method
                    req = session.head(url, allow_redirects=opt.get('follow_redirects', True),
                                       timeout=opt['timeout'])
                else:
                    # Makes the request with POST method
                    req = session.post(url, data=payload, allow_redirects=False,
                                       files=files, timeout=opt['timeout'])
                    # Make sure it follows redirects safely within max_redirects
                    seen_urls = {url}
                    redirects_left = max_redirects
                    while opt.get('follow_redirects', True) and req.status_code == 301:
                        location = req.headers.get('Location')
                        if not location:
                            break
                        next_url = urlparse.urljoin(req.url or url, location)
                        if redirects_left <= 0 or next_url in seen_urls:
                            from lib import requests
                            raise requests.TooManyRedirects(
                                'Exceeded %d redirects or detected redirect loop' % max_redirects,
                                response=req,
                            )
                        seen_urls.add(next_url)
                        redirects_left -= 1
                        req = session.post(next_url, data=payload, allow_redirects=False,
                                           files=files, timeout=opt['timeout'])

            elif opt.get('only_headers', False):
                info_dict = fill_fields_pre(url, opt, proxy_data, file_name)
                # Makes the request with HEAD method
                req = session.head(url, allow_redirects=opt.get('follow_redirects', True),
                                   timeout=opt['timeout'])
            else:
                info_dict = fill_fields_pre(url, opt, proxy_data, file_name)
                # Makes the request with GET method
                req = session.get(url, allow_redirects=opt.get('follow_redirects', True),
                                  timeout=opt['timeout'])
        except Exception as e:
            if cb_key is not None:
                _circuit_breaker.record_failure(cb_key, is_probe=is_probe)
                cb_recorded = True
            elapsed = time.time() - inicio
            info_dict.append(('Success', 'False'))
            info_dict.append(('Response code', str(e)))
            info_dict.append(('Finished in', elapsed))
            if not opt.get('ignore_response_code', False) and not proxy_data.get('stat', '') and not opt.get('alfa_s', False):
                show_infobox(info_dict)
            return _build_error_response(url=url, error=str(e), code=0, elapsed=elapsed)

        response_code = req.status_code
        response['url'] = req.url

        response['data'] = req.content if req.content else ''

        if type(response['data']) is not str:
            try:
                response['data'] = response['data'].decode('utf-8')
            except Exception:
                response['data'] = response['data'].decode('ISO-8859-1')

        if req.headers.get('Server', '').startswith('cloudflare') and response_code in [429, 503, 403]\
                and not opt.get('CF', False) and not opt.get('post', None):
            if 'Px-Host' in req_headers:  # first try with proxy
                logger.debug("CF retry with google translate for domain: %s" % domain)
                from lib import proxytranslate
                gResp = proxytranslate.process_request_proxy(opt.get('real-url', url))
                if gResp:
                    req = gResp['result']
                    response_code = req.status_code
                    response['url'] = gResp['url']
                    response['data'] = gResp['data']
            else:
                logger.debug("CF retry with proxy for domain: %s" % domain)
                from random import choice
                cf_proxy = choice(cf_proxy_list)
                if not opt.get('headers'):
                    opt['headers'] = {}
                opt['headers']['Px-Host'] = domain
                opt['headers']['Px-Token'] = cf_proxy['token']
                opt['real-url'] = url
                ret = downloadpage(urlparse.urlunparse((parse.scheme, cf_proxy['url'], parse.path, parse.params, parse.query, parse.fragment)), **opt)
                ret.url = url
                if cb_key is not None:
                    if getattr(ret, 'success', False):
                        _circuit_breaker.record_success(cb_key)
                    else:
                        _circuit_breaker.record_failure(cb_key, is_probe=is_probe)
                    cb_recorded = True
                return ret

        if cb_key is not None:
            if response_code == 429 or (isinstance(response_code, int) and response_code >= 500):
                _circuit_breaker.record_failure(cb_key, is_probe=is_probe)
            else:
                _circuit_breaker.record_success(cb_key)
            cb_recorded = True

        if not response['data']:
            response['data'] = ''

        try:
            response['json'] = to_utf8(req.json())
        except Exception:
            response['json'] = dict()

        response['code'] = response_code
        response['error'] = ''
        response['headers'] = req.headers
        response['cookies'] = req.cookies

        info_dict, response = fill_fields_post(info_dict, req, response, req_headers, inicio)

        if opt.get('cookies', True):
            has_cookie_update = bool(getattr(req, 'cookies', None)) or any(
                str(k).lower() == 'set-cookie' for k in (getattr(req, 'headers', None) or {})
            )
            if has_cookie_update:
                save_cookies(alfa_s=opt.get('alfa_s', False))

        if 'api.themoviedb' not in url and not opt.get('alfa_s', False):
            show_infobox(info_dict)
        if not config.get_setting("debug"):
            logger.info('Page URL:', url)
        return type('HTTPResponse', (), response)
    finally:
        if opened_file is not None:
            opened_file.close()
        if cb_key is not None and is_probe and not cb_recorded:
            _circuit_breaker.release_probe(cb_key)

def fill_fields_pre(url, opt, proxy_data, file_name):
    info_dict = []

    try:
        info_dict.append(('Timeout', opt['timeout']))
        info_dict.append(('URL', url))
        info_dict.append(('Domain', urlparse.urlparse(url)[1]))
        if opt.get('post', None):
            info_dict.append(('Petition', 'POST' + proxy_data.get('stat', '')))
        else:
            info_dict.append(('Petition', 'GET' + proxy_data.get('stat', '')))
        info_dict.append(('Download Page', not opt.get('only_headers', False)))
        if file_name: info_dict.append(('Upload File', file_name))
        info_dict.append(('Use cookies', opt.get('cookies', True)))
        info_dict.append(('Cookie file', cookies_file))
    except Exception:
        import traceback
        logger.error(traceback.format_exc(1))

    return info_dict


_SENSITIVE_HEADERS = frozenset({
    'authorization',
    'proxy-authorization',
    'cookie',
    'set-cookie',
    'px-token',
    'x-api-key',
})


def _redact_header_value(header_name, value):
    if str(header_name).lower() in _SENSITIVE_HEADERS:
        return '[REDACTED]'
    return value


def fill_fields_post(info_dict, req, response, req_headers, inicio):
    try:
        cookies_summary = '[REDACTED]' if getattr(req, 'cookies', None) else ''
        info_dict.append(('Cookies', cookies_summary))
        info_dict.append(('Data Encoding', req.encoding))
        info_dict.append(('Response code', response['code']))

        if response['code'] == 200:
            info_dict.append(('Success', 'True'))
            response['success'] = True
        else:
            info_dict.append(('Success', 'False'))
            response['success'] = False

        info_dict.append(('Response data length', len(response['data'])))

        info_dict.append(('Request Headers', ''))
        for header in req_headers:
            info_dict.append(('- %s' % header, _redact_header_value(header, req_headers[header])))

        info_dict.append(('Response Headers', ''))
        for header in response['headers']:
            info_dict.append(('- %s' % header, _redact_header_value(header, response['headers'][header])))
        info_dict.append(('Finished in', time.time() - inicio))
    except Exception:
        import traceback
        logger.error(traceback.format_exc(1))

    return info_dict, response
