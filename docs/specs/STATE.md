# STATE.md — Stato Sessione & Roadmap

- **Ultimo aggiornamento**: 2026-11-28 (Milestone 2 — Zero Freeze UI & Background completata)
- **Stato attuale**: Completate Milestone 1 e Milestone 2 (`service.py` non bloccante con `waitForAbort` e uscita immediata su `abortRequested()`, chiusura garantita `DialogProgress*` in `try...finally` / `platformtools.progress_dialog`, `set_workers()` & `ThreadPoolExecutor` limitati a `<= 8`, rimozione busy-wait e deadlock `update_lock` in `specials/globalsearch.py`).
- **Blocco attesa**: Nessuno. Pronto per Milestone 3.

## File Modificati / Creati (Milestone 2)
- `docs/specs/CONTRACTS.md`: congelati contratti Milestone 2 (lifecycle `service.py`/`Monitor`, `DialogProgress*` `try...finally`, cap worker `<= 8`, lock/condition `globalsearch`).
- `tests/stubs/kodi_stubs.py`, `tests/unit/test_milestone2_ui_background.py`: 14 unit test offline (uscita immediata `service.py` su `abortRequested()`, timeout `join_threads`, `AddonMonitor` con `waitForAbort`, cap `set_workers()`/`render_items()`, deadlock/busy-wait `globalsearch`, chiusura `DialogProgress*` su eccezione/cancel).
- `service.py`: `sys.path.append(librerias)`, `super().__init__()` in testa ad `AddonMonitor`, `self.waitForAbort()`, `run_service(monitor=...)`, `join_threads(timeout=5.0)`, `check_for_update()` con `p_dialog.close()` in `finally:`.
- `specials/search.py`, `specials/globalsearch.py`: `set_workers()` unificato con cap `MAX_SEARCH_WORKERS = 8` (default `min(8, (os.cpu_count() or 2) + 2)`), `progress_dialog` in `channel_search`, `threading.Condition` in `getActions`, `with update_lock:` in `update`/`onAction`, `monitor.waitForAbort()`.
- `platformcode/` (`platformtools.py`, `launcher.py`, `xbmc_videolibrary.py`, `backup.py`, `checkhost.py`, `download_and_play.py`, `elementum_download.py`, `infoplus.py`, `recaptcha.py`, `updater.py`, `xbmc_info_window.py`): aggiunto `progress_dialog`, `try...finally` sui progress dialog, `handle_wait` sicuro su `<= 0`, singolo `xbmc.Monitor()` + `waitForAbort()`, `max_workers <= 8`.

## Risultati Verifica (Milestone 2)
- `python -m pytest tests/unit -v`: **23 passed** in 0.93s (Python 3.14.10; 9 Milestone 1 + 14 Milestone 2).
- `python -m ruff check --select E9,F,E722,B tests/stubs/ tests/unit/ tests/conftest.py`: **All checks passed!**.
- `python -m ruff check --select E9,F821 service.py specials/search.py specials/globalsearch.py platformcode/ tests/stubs/ tests/unit/`: **All checks passed!**.
- `python -m py_compile ...` sui 16 file Python modificati/creati: **OK (exit 0)**.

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
