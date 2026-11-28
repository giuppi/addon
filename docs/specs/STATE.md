# STATE.md — Stato Sessione & Roadmap

- **Ultimo aggiornamento**: 2026-11-28 (Milestone 1 — Anti-Freeze Rete completata)
- **Stato attuale**: Completata Milestone 1 (stub Kodi headless in `tests/`, test `pytest` TDD Red→Green su `core/httptools.py`, timeout `(connect, read)` di default, max redirect `5` con loop check, circuit breaker per `(host, service_type)` con cooldown configurabile).
- **Blocco attesa**: Nessuno. Pronto per Milestone 2.

## File Modificati / Creati (Milestone 1)
- `tests/stubs/__init__.py`, `tests/stubs/kodi_stubs.py`: stub headless stdlib per `xbmc`, `xbmcaddon`, `xbmcgui`, `xbmcplugin`, `xbmcvfs`.
- `tests/conftest.py`: path hygiene (`lib/` appeso, non `insert(0)`) + autouse reset circuit breaker.
- `tests/unit/__init__.py`, `tests/unit/test_httptools.py`: 9 unit test offline (timeout `0`/`None` & hang, redirect loop GET/POST, 503 ripetuti & recovery/re-open circuit breaker, cookie lock safety).
- `core/httptools.py`: `_normalize_timeout` (`(connect, read)` >= 1s, default 5s), `_normalize_max_redirects` (default 5 + cycle check POST), `_DomainCircuitBreaker` (N=3 in 60s, cooldown default 120s configurabile via `cb_cooldown`), `with cookies_lock:`, chiusura file handle.
- `docs/specs/CONTRACTS.md`: aggiornato contratto timeout tupla `(connect, read)`, `max_redirects=5` e circuit breaker.

## Risultati Verifica (Milestone 1)
- `python -m pytest tests/unit -v`: **9 passed** in 0.46s (Python 3.14.10).
- `python -m ruff check --select E9,F,E722,B core/httptools.py tests/conftest.py tests/stubs/ tests/unit/`: **All checks passed!**.
- `python -m py_compile core/httptools.py tests/conftest.py tests/stubs/kodi_stubs.py tests/unit/test_httptools.py`: **OK (exit 0)**.

## Top 5 Azioni Più Urgentemente Validate (Evidenze Reali)

1. **[P0 — Bloccante Python 3.11/3.12+ & Kodi 21/22] Rimuovere shadowing `lib/` e isolare `js2py`**
   - *Evidenze*: `default.py:23`, `service.py:23`, `contextmenu.py:14` fanno `sys.path.insert(0, librerias)`, causando crash immediato su stdlib `collections` -> `lib/reprlib/__init__.py:7` (`ImportError`). Inoltre `lib/js2py/utils/injector.py:264` va in `RuntimeError` su Python 3.12+ (`lib/cloudscraper/__init__.py:135` lo usa di default; `servers/doodstream.py:4`, `servers/streamtape.py:9`, `servers/mystream.py:7` lo importano a top-level).
2. **[P0 — Cause-Freeze Rete/CPU] Timeout HTTP obbligatori, fix TTL DoH e rimozione busy-wait/deadlock**
   - *Evidenze*: `core/httptools.py:60,329` trasforma `timeout=0` in `None`; 11 chiamate in `core/tvdb.py` (`411..1012`), `platformcode/checkhost.py:106`, `platformcode/updater.py:39,87`, `core/downloader.py:277,286,405`, `core/downloadtools.py:695`, `core/support.py:191,1100,1691` sono prive di timeout. `core/resolverdns.py:103,142` usa `current_date` statico per TTL cache DNS. `specials/globalsearch.py:159-162` ha `# time.sleep(0.1)` commentato (100% CPU spin) e `update_lock` non rilasciato su `self.exit` (`globalsearch.py:442-445`). `specials/search.py:35` e `globalsearch.py:35` lasciano `ThreadPoolExecutor(max_workers=None)`.
3. **[P0 — Fondamenta TDD] Suite `pytest` headless con stub Kodi + `ruff` + CI su PR**
   - *Evidenze*: `tests/test_generic.py:19` richiede `sakee` e rete live; `.github/workflows/tests.yml` è solo `workflow_dispatch` su Python 3.9 senza test unitari né linting.
4. **[P1 — Freeze UI Kodi] Chiusura garantita `DialogProgress*` (`try...finally`) e wrapper Kodi 20–22**
   - *Evidenze*: ~20+ usi senza `try...finally` (`specials/search.py:200,254,301`, `specials/news.py:245`, `core/videolibrarytools.py:124,632`, `core/downloadtools.py:274,523`, `core/filetools.py:304,345,365,393,400`, `platformcode/platformtools.py:1291`, `service.py:134`, `platformcode/launcher.py:348`). `platformtools.py:626,628` usa `setInfo()` deprecato; `service.py:354` dorme fino a 60s in `AddonMonitor.__init__` prima di `super().__init__()`; `xbmc_videolibrary.py:51` istanzia `xbmc.Monitor()` dentro il loop.
5. **[P1 — Security Hardening] Sanitizzazione path download, rimozione `eval`/`exec` core e scrubbing log**
   - *Evidenze*: `core/downloadtools.py:80,89` ha `return s` dentro il `for` loop (non rimuove `/:*?"<>|`); `core/filetools.py:61` e `specials/downloads.py:1032` consentono `/` e `..`; `core/downloader.py:355` e `specials/tvmoviedb.py:2840` usano `eval()`; `core/httptools.py:493,507-508` logga cookie e header sensibili in chiaro.

## Prossimo Step — Milestone 2 (Path Hygiene `lib/`, DNS TTL & Timeout Callers)
1. Applicare `sys.path.append(librerias)` su `default.py`, `service.py`, `contextmenu.py`, `platformcode/contextmenu/tvshow_options.py` + test import su Python 3.11/3.12+.
2. Fix `core/resolverdns.py` (`current_date` dinamico in `_resolve()`, `try...finally` su `conn.close()`) e aggiungere `timeout` esplicito ai caller HTTP diretti (`core/tvdb.py`, `core/downloader.py`, `core/downloadtools.py`, `core/support.py`, `platformcode/checkhost.py`, `platformcode/updater.py`).
3. Isolare `js2py` (`lib/cloudscraper`, `servers/doodstream.py`, `servers/streamtape.py`, `servers/mystream.py`) e aggiungere `ruff.toml` + workflow CI PR (`tests/unit`).
