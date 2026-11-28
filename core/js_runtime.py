# -*- coding: utf-8 -*-
"""Fault-tolerant wrappers for js2py and lib/cloudscraper with execution timeout."""

import contextlib
import io
import sys
import threading

from platformcode import logger


class JSRuntimeError(RuntimeError):
    """Structured error raised when JS execution or runtime loading fails."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


_JS2PY_LOCK = threading.Lock()
_JS2PY_PROBED = False
_JS2PY_MODULE = None
_JS2PY_ERROR = None


def _load_js2py():
    """Lazy-load lib.js2py once, disabling pyimport and guarding Python 3.12+ incompatibilities."""
    global _JS2PY_PROBED, _JS2PY_MODULE, _JS2PY_ERROR
    with _JS2PY_LOCK:
        if _JS2PY_PROBED:
            if _JS2PY_MODULE is None:
                raise JSRuntimeError("E_JS_UNSUPPORTED", _JS2PY_ERROR or "js2py non disponibile")
            return _JS2PY_MODULE

        _JS2PY_PROBED = True
        if sys.version_info >= (3, 12):
            _JS2PY_ERROR = "js2py non compatibile con Python %d.%d" % sys.version_info[:2]
            logger.info("js_runtime: %s (E_JS_UNSUPPORTED)" % _JS2PY_ERROR)
            raise JSRuntimeError("E_JS_UNSUPPORTED", _JS2PY_ERROR)

        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                from lib import js2py
            js2py.disable_pyimport()
            _JS2PY_MODULE = js2py
            return _JS2PY_MODULE
        except Exception as exc:
            _JS2PY_ERROR = str(exc)
            logger.error("js_runtime: caricamento js2py fallito (E_JS_UNSUPPORTED): %s" % exc)
            raise JSRuntimeError("E_JS_UNSUPPORTED", _JS2PY_ERROR) from exc


def is_js2py_available():
    """Return True if js2py loads cleanly on the active Python runtime."""
    try:
        _load_js2py()
        return True
    except JSRuntimeError:
        return False


def eval_js(code, bindings=None, timeout=5.0, execute_only=False, attr=None, call_args=None):
    """Evaluate JS code in a daemon thread with disable_pyimport() and bounded timeout."""
    if not code:
        raise JSRuntimeError("E_JS_EVAL", "Codice JS vuoto")
    timeout = max(0.05, float(timeout))
    js2py = _load_js2py()
    try:
        js2py.disable_pyimport()
    except Exception:
        pass

    box = {}

    def _runner():
        try:
            if bindings is not None or execute_only or attr is not None:
                ctx = js2py.EvalJs(bindings or {})
                if execute_only:
                    ctx.execute(code)
                    res = getattr(ctx, attr) if attr else None
                else:
                    res = ctx.eval(code)
            else:
                res = js2py.eval_js(code)
            if call_args is not None and callable(res):
                res = res(*call_args)
            box["result"] = res
        except Exception as exc:
            box["error"] = exc

    worker = threading.Thread(target=_runner, daemon=True)
    worker.start()
    worker.join(timeout=timeout)

    if worker.is_alive():
        raise JSRuntimeError("E_NET_TIMEOUT", "Timeout esecuzione JS (%.2fs)" % timeout)

    if "error" in box:
        exc = box["error"]
        msg = str(exc)
        code_err = "E_JS_UNSUPPORTED" if "bytecode" in msg.lower() else "E_JS_EVAL"
        raise JSRuntimeError(code_err, msg)

    return box.get("result")


def _load_cloudscraper():
    """Lazy-load lib.cloudscraper."""
    try:
        from lib import cloudscraper
        return cloudscraper
    except Exception as exc:
        raise JSRuntimeError("E_JS_UNSUPPORTED", "cloudscraper non caricabile: %s" % exc) from exc


def create_cloudscraper_session(interpreter=None, fallback_to_requests=True, **kwargs):
    """Create a cloudscraper session with safe interpreter selection and requests fallback."""
    kwargs.setdefault("auto_refresh_on_403", False)
    chosen = interpreter
    if not chosen:
        chosen = "js2py" if is_js2py_available() else "native"

    try:
        cs = _load_cloudscraper()
        return cs.create_scraper(interpreter=chosen, **kwargs)
    except Exception as exc:
        logger.error("js_runtime: create_scraper(interpreter=%s) fallito: %s" % (chosen, exc))
        if chosen != "native":
            try:
                cs = _load_cloudscraper()
                return cs.create_scraper(interpreter="native", **kwargs)
            except Exception as exc2:
                logger.error("js_runtime: fallback native fallito: %s" % exc2)
        if fallback_to_requests:
            from lib import requests
            return requests.Session()
        raise JSRuntimeError("E_JS_UNSUPPORTED", str(exc)) from exc
