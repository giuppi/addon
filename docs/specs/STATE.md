# STATE.md — Stato Sessione & Roadmap

- **Ultimo aggiornamento**: 2026-11-29 (Completata **Milestone 10 (`C2-05`)** in TDD — **94 passed**)
- **Stato attuale**: **Milestone 0–10 completate** (**Ciclo 1 + Ciclo 2 chiusi**, **94 passed**).
- **Release Readiness**: **Ready for UAT on Real Kodi**. Core, UI/background, runtime Kodi 19–22, sicurezza, integrità `db.sqlite` (M6), trappole UI/telecomando (M7), persistenza atomica & cookie throttle (M8), pipeline playback/resolver/autoplay (M9), stato globale concorrente / cap ThreadPool / performance low-RAM (M10), packaging `.zip` e suite offline (`pytest tests/unit` + `ruff` + `tools/health_check.py` + `tools/build_release.py`) sono verdi.

## Roadmap Ciclo 2 (Milestone 6 → 10)
Dettaglio tecnico, evidenze e test RED→GREEN in `docs/specs/AUDIT_CYCLE2.md`:
- **Milestone 6 (`C2-01`, P0) — COMPLETATA**: Integrità & Concurrency `db.sqlite` — `RLock` in `core/__init__.py:nested_dict_sqlite`, `create_db()` con `journal_mode=WAL` + `timeout=15` + auto-recovery corruzione; `lib/sqlitedict.py` con `PRAGMA synchronous=NORMAL`, `PRAGMA busy_timeout`, `RLock`, bounded RAM cache `OrderedDict(256)` (`tests/unit/test_milestone6_sqlite_integrity.py`, 3 test).
- **Chiusura Gap Audit M1/M5 — COMPLETATA**: `timeout=` esplicito su tutte le 22 chiamate HTTP dirette in `core/tvdb.py` (11x), `platformcode/checkhost.py:108`, `core/downloader.py:279,288,412`, `core/downloadtools.py:695`, `core/support.py:191,1100,1691`, `platformcode/xbmc_videolibrary.py:517`, `specials/addonfavorites.py:446`, `specials/setting.py:1199`; parity `xbmcvfs.validatePath`/`makeLegalFilename` in `service.py:16-20`; `tools/UserAgent.csv` incluso in `tools/build_release.py` (3 nuovi test + aggiornamento M5).
- **Milestone 7 (`C2-02`, P0) — COMPLETATA**: Trappole UI `WindowXML`/`WindowXMLDialog` — `try...finally: busy(False)` + null-guard in `specials/globalsearch.py`, deadline su `while not isPlaying()` in `platformcode/platformtools.py` (`fakeVideo`), `platformcode/infoplus.py`, `specials/trailertools.py` (rimosso `xbmc.sleep`), gestione prioritaria `BACKSPACE`/`EXIT` + null-guard in `InfoWindow`/`infoplus` + `onAction()` in `Register` (`tests/unit/test_milestone7_ui_dialog_traps.py`, 6 test).
- **Milestone 8 (`C2-03`, P0) — COMPLETATA**: Persistenza Atomica & I/O eMMC — chiusura `xbmcvfs.File` in `core/filetools.py:read()`, write atomica tmp+`os.replace()` in `filetools.write()`, backup/recovery JSON in `core/jsontools.py:get_node_from_file()`/`update_node()`, write atomica & condizionale su `cookies.dat` in `core/httptools.py` (`tests/unit/test_milestone8_atomic_persistence.py`, 4 test).
- **Milestone 9 (`C2-04`, P0) — COMPLETATA**: Pipeline Playback & Resolver — `DialogProgress` in `try...finally` + check `iscanceled()` in `core/servertools.py`, fix mutazione classe `Item` e attesa player in `core/autoplay.py`, `default_headers.copy()` + bounds-check + `setResolvedUrl(False)` su errore InputStream in `platformcode/platformtools.py`, daemon thread e `NextDialog(..., info_path=...)` in `platformcode/xbmc_videolibrary.py` (`tests/unit/test_milestone9_playback_resolver.py`, 4 test).
- **Milestone 10 (`C2-05`, P1) — COMPLETATA**: Stato Globale Concorrente & Risorse Low-RAM — TTL dinamico + `raise` in `core/resolverdns.py`, `otmdb_global` thread-local + cap `_TMDB_THREADS <= 8` in `core/tmdb.py`, `scoped_timeout()` thread-local in `core/httptools.py` & `core/servertools.py`, cap `max_workers <= 8` su tutti gli 11 `ThreadPoolExecutor` (`core/servertools.py`, `core/support.py`, `core/trakt_tools.py`, `specials/videolibrary.py`, `specials/community.py`, `specials/trailertools.py`), JSON compatto in `core/item.py:tourl()` e fix ReDoS VTT in `core/support.py:vttToSrt()` (`tests/unit/test_milestone10_concurrency_perf.py`, 5 test; totale suite `94 passed`).

## File Modificati / Creati (Fase 5)
- `addon.xml`: aggiunto `<import addon="xbmc.python" version="3.0.0"/>` in `<requires>`, reso `optional="true"` `script.module.web-pdb`, aggiornato `<news>` per `v1.7.8 (vNext-rc1)`.
- `.gitignore`: aggiunto `dist/`.
- `tools/build_release.py`: packager minimale stdlib-only che valida `addon.xml`, `LICENSE` GPL-3.0 e asset, generando `dist/plugin.video.s4me-<version>.zip` con soli file runtime (esclusi `.git/`, `.github/`, `.agent/`, `docs/`, `tests/`, `tools/`, `AGENTS.md`, `GEMINI.md`, `__pycache__/`, `*.pyc`).
- `.github/workflows/ci.yml`: aggiunto `tools/build_release.py` al check `ruff` e step `Build and verify Kodi release ZIP`.
- `tests/unit/test_milestone5_release.py`: verifica metadata `addon.xml` e contenuto/esclusioni dello `.zip` generato.
- `docs/specs/HEALTH_REPORT.md`: report generato da `python tools/health_check.py --md-out docs/specs/HEALTH_REPORT.md` (50/58 canali healthy, 120/128 server healthy).
- `docs/specs/UAT_CHECKLIST.md`: checklist operativa in 9 scenari per UAT su Kodi reale con riscontri esatti in `kodi.log`.

## Hotfix Post-UAT Android TV Box
- `docs/specs/CONTRACTS.md` (Sezione 6): congelato invariante `globalsearch.SearchWindow` (divieto di reset `self.channels` in `timer()`, accesso bounds-safe sul backing array `self.channels`), oltre ai contratti `launcher.showOnce()`, `xbmc_videolibrary.set_content()` e `updater.check(background=True)`.
- `specials/globalsearch.py`: rimosso `self.channels = []` in `timer()`, introdotti helper `_get_channel_item()`, `_populate_results()` e `_sync_selected_channel_results()`, eliminato `self.CHANNELS.getListItem(...)` da `update()`, `onAction()` e `onClick()`.
- `platformcode/launcher.py`: protetto `showOnce()` con `_show_once_lock`, salvataggio `show_once=True` **prima** di `ask_set_content()` e su ripristino `settings.xml` vuoto.
- `platformcode/xbmc_videolibrary.py`: selezione scraper sicura senza `ValueError`, rimossa duplicazione `movie`/`tvshow` e fallback `strSettings=""` se `addon_data/<scraper>/settings.xml` assente su Kodi 20–22.
- `resources/settings.xml` & `platformcode/updater.py`: `addon_update_enabled` default `"false"`, `urlopen(..., timeout=10)`, `calcCurrHash(background=True)` non sovrascrive build locali/UAT con `master.zip`.
- `service.py`: aggiunto helper `_safe_int()` per `scheduleUpdater()`, `onSettingsChanged()` e `scheduleVideolibrary()` (`addon_update_timer` default `>= 1`, `everyday_delay` default `0` contro `TypeError: NoneType`).
- `tests/unit/test_milestone2_ui_background.py`: aggiunti `_KodiControlList` stub, `test_globalsearch_timer_does_not_corrupt_channels_and_raise_index_error`, `test_globalsearch_update_safe_when_controllist_has_async_lag`, `test_launcher_show_once_persists_flag_before_wizard_and_prevents_reentry`, `test_xbmc_videolibrary_set_content_handles_missing_scraper_settings_xml`, `test_updater_background_does_not_overwrite_local_build_when_hash_unknown`, `test_service_schedule_updater_and_settings_changed_handle_none_timer`, `test_globalsearch_does_not_focus_empty_results`.
- `lib/cloudscraper/__init__.py` & `core/js_runtime.py`: rilascio `current_concurrent_requests` in `finally` dopo `perform_request()` (risolto self-deadlock infinito su HTTP 403 `auto_refresh_on_403`), timeout tupla `(5, 10)` in `_refresh_session()`, wait concorrenza limitato a `15s`, `auto_refresh_on_403=False` di default in `create_cloudscraper_session()`.
- `servers/vidxgo.py` & `specials/globalsearch.py`: `_vidxgo_resolve()` con budget max `15s`, timeout tupla `(5, 8)` e check `Monitor.abortRequested()`; rimosso `setFocusId(RESULTS)` su lista vuota in `globalsearch.update()`.
- `tests/unit/test_milestone3_runtime_deps.py`: aggiunti `test_cloudscraper_403_auto_refresh_does_not_deadlock` e `test_vidxgo_resolve_bounded_and_uses_tuple_timeout`.
- `specials/news.py`, `channels/altadefinizioneclick.json` & `core/tmdb.py`: guard `callable(getattr(modulo, 'newest', None))` in `get_newest()`, fix `ZeroDivisionError` su `pendent` vuoto + chiusura `progreso` in `try...finally` + `Monitor.waitForAbort()` + guard `mode == 'normal'` in `novedades()`, disabilitato `include_in_newest` in `altadefinizioneclick.json`, abbassato log zero-risultati `Tmdb.__search()` da `logger.error` a `logger.debug`; aggiunti test `test_news_get_newest_skips_channel_without_newest`, `test_news_novedades_closes_progress_in_finally_and_uses_wait_for_abort`, `test_tmdb_search_no_results_logs_debug_not_error`.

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
