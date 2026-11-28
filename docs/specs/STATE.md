# STATE.md — Stato Sessione & Roadmap

- **Ultimo aggiornamento**: 2026-11-28 (Milestone 4 — Automazione & Hardening completata — **Release Ready**)
- **Stato attuale**: Completate tutte le Milestone 1–4. Hardening sicurezza completo (`eval`/`exec` rimossi da core/specials/servers, `safe_import`, redazione cookie/token in `core/httptools.py` e `platformcode/logger.py`, scrubbing upload `kodi.log`, rimozione `urllib3.disable_warnings()`, path confinement in `core/filetools.py` & `specials/downloads.py`), CLI headless di health-check in `tools/health_check.py`, e CI GitHub Actions su PR/push in `.github/workflows/ci.yml` (matrice Python `3.9`, `3.11`, `3.12`).
- **Release Readiness**: **READY (con note residue tracciate)**. Core, UI/background, runtime Kodi 19–22, sicurezza e suite offline (`pytest tests/unit` + `ruff` + `tools/health_check.py`) sono verdi. Restano tracciati come debito non-bloccante di manutenzione canali/server: (a) 8 canali degradati offline (`animeuniverse`, `guardaserieclick`, `ilgeniodellostreaming`, `italiaserie`, `streamtime` per chiave mancante in `channels.json`; `discoveryplus` e `mediasetplay` per HTTP a import-time; `youtube_channel` senza `.json`), (b) 8 server degradati (`clicknupload` `SyntaxError`, `gamovideo` `alfaresolver_py3`, 5 `.json` senza campo `id`, `unsupported` senza `.py`), (c) esecuzione della matrice CI remota Python 3.9/3.11/3.12 su GitHub Actions (ambiente locale su Python 3.14.10).

## File Modificati / Creati (Milestone 4)
- `docs/specs/CONTRACTS.md`: aggiunta Sezione 8 (contratti sicurezza `eval`/`exec`/`safe_import`, scrubbing log/header, TLS warning, path confinement, health-check CLI).
- `docs/specs/SECURITY.md`: report audit `[SECURITY-AUDIT-GATE]` completo con stato mitigazioni e debito residuo tracciato.
- `tests/unit/test_milestone4_security_health.py`: 18 unit/contract test offline per assenza `eval`/`exec`, safe deserialization, `safe_import`, AST evaluators, redazione log/header, traversal e health-check CLI.
- `core/scrapertools.py`, `core/scraper.py`, `core/videolibrarytools.py`, `specials/news.py`, `specials/videolibrary.py`: introdotto `scrapertools.safe_import()` al posto di `exec("import ...")`.
- `core/downloader.py`, `specials/tvmoviedb.py`, `servers/userload.py`, `servers/zippyshare.py`: eliminati tutti gli `eval()` con `json.loads`/`ast.literal_eval` e parser AST ristretti (`_parse_mal_items`, `_safe_eval_str_expr`, `_safe_eval_arith`).
- `core/httptools.py`, `platformcode/logger.py`, `specials/setting.py`: rimossa soppressione globale `urllib3.disable_warnings`, aggiunta redazione cookie/header sensibili in `fill_fields_post()`, aggiunto `logger.sanitize_log_text()` applicato prima dell'upload pastebin.
- `core/filetools.py`, `specials/downloads.py`: indurito `validate_path()` contro `..` e introdotto `_safe_download_path()` (`filetools.safe_join`) sui path letti da JSON.
- `tools/health_check.py`: script CLI headless offline (`--json-out`, `--md-out`, `--allow-network`, `--strict`) con blocco socket di default per verificare `channels.json`, `channels/` e `servers/`.
- `.github/workflows/ci.yml`: workflow GitHub Actions su `push` e `pull_request` (Python `3.9`, `3.11`, `3.12`) con `ruff check`, `pytest tests/unit -v`, `tools/health_check.py` e upload artifact report.

## Risultati Verifica (Milestone 4 — Finale)
- `python -m pytest tests/unit -v`: **55 passed** in ~2.2s su Python 3.14.10 (9 Milestone 1 + 14 Milestone 2 + 14 Milestone 3 + 18 Milestone 4).
- `ruff check --select E9,F,E722,B` su `tests/unit/`, `tests/stubs/`, `tests/conftest.py`, `tools/health_check.py`, `core/httptools.py`, `core/hlsdl.py`, `core/js_runtime.py`, `platformcode/logger.py`, `servers/userload.py`, `servers/zippyshare.py`: **All checks passed!**.
- `ruff check --select E9,F821` su `core/httptools.py`, `core/hlsdl.py`, `core/item.py`, `core/js_runtime.py`, `core/resolverdns.py`, `core/scraper.py`, `core/scrapertools.py`, `platformcode/`, `service.py`, `default.py`, `channelselector.py`, `contextmenu.py`: **All checks passed!**.
- `python -m py_compile` su tutti i file modificati/creati in Milestone 4: **OK (exit 0)**.
- `python tools/health_check.py`: `channels.json=VALID` (`direct=39`, `findhost=5`), `channels=50/58` (`active=24`, `degraded=8`), `servers=120/128` (`active=110`, `degraded=8`).

## Riepilogo Milestone Precedenti
- **Milestone 1**: Fix timeout/redirect/circuit breaker `core/httptools.py`, TTL dinamico `core/resolverdns.py`, timeout caller diretti, fondazione `tests/unit` + `tests/stubs/kodi_stubs.py` (9 test).
- **Milestone 2**: Hardening `service.py`/`AddonMonitor`, `DialogProgress*` `try...finally`, cap `MAX_SEARCH_WORKERS = 8`, fix busy-spin/deadlock `specials/globalsearch.py` (14 test).
- **Milestone 3**: Isolamento `js2py`/`cloudscraper` in `core/js_runtime.py`, `sys.path.append(librerias)`, API Kodi 20–22 (`xbmcvfs`, `InfoTagVideo`, `xbmc.Actor`, Kodi 22 `piers`), hardening HLS & path download (14 test).
