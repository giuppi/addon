# STATE.md — Stato Sessione & Roadmap

- **Ultimo aggiornamento**: 2026-11-28 (Fase 0 — Audit & Governance completata)
- **Stato attuale**: Presa in carico completata. Zero file Python applicativi modificati. Governance documentale creata (`AGENTS.md`, `GEMINI.md`, `.agent/rules/00-core-governance.md`, `docs/specs/*.md`).
- **Blocco attesa**: In attesa approvazione esplicita dell'utente prima di avviare la Milestone 1.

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

## Prossimo Task Esatto — Milestone 1 (Fondamenta Test & Compatibilità Python 3.11/3.12+)
1. Creare stub Kodi headless (`tests/stubs/kodi_stubs.py`) + configurazione `pytest` (`tests/unit/`).
2. Scrivere test unitari (Red) per: import/path precedence (`lib/reprlib` non deve oscurare stdlib), lazy/safe fallback `js2py`, `Item` roundtrip.
3. Applicare fix minimo su `default.py`, `service.py`, `contextmenu.py`, `platformcode/contextmenu/tvshow_options.py` (`sys.path.append` invece di `insert(0, ...)`) e isolamento `js2py` (`lib/cloudscraper` / `servers/`).
4. Aggiungere configurazione `ruff` + workflow CI PR (`tests/unit` su Python 3.9, 3.11, 3.12).
