# TESTING.md — Strategia Test Headless & CI

## 1. Stato Attuale Rilevato (`tests/` e `.github/`)
- **`tests/test_generic.py`**: test live end-to-end basato su `unittest` + `sakee` + `HtmlTestRunner` + `parameterized`.
  - Esegue scraping reale su rete di tutti i canali attivi e verifica `test_video_exists`/`get_video_url` sui server trovati.
  - Richiede dipendenze esterne non vendored (`sakee`, `HtmlTestRunner` da GitHub, `parameterized`) installate a runtime in `tests/run.sh:6-9`.
  - In ambiente offline/headless senza `sakee`, `tests/test_generic.py` fallisce all'import (`from sakee import addoninfo`, riga 19).
- **`.github/workflows/tests.yml`**: triggerato solo manualmente (`workflow_dispatch`, riga 3), gira su `macos-latest` con Python `3.9` (riga 15) — nessuna matrice Python 3.11/3.12+ e nessuna verifica automatica su PR/push!
- **`.github/workflows/updateDomains*.yml`**: cron giornaliero (`30 17 * * *`) su `ubuntu-24.04` con `tools/updateDomains.py`. Nota: `tools/updateDomains.py:16` usa `httplib2.Http()` senza timeout esplicito.
- **Ambiente locale**: Python `3.14.10` installato; `pytest`, `ruff`, `sakee`, `requests` di sistema non ancora installati nell'interprete globale (verificato in Fase 0).

## 2. Strategia Target (`tests/unit/` + CI)
1. **Zero Dipendenza da Rete nei Test Core**:
   - Creare `tests/conftest.py` (o helper `tests/stubs/kodi_stubs.py`) con stub leggeri in pure stdlib Python per `xbmc`, `xbmcgui`, `xbmcplugin`, `xbmcaddon`, `xbmcvfs`.
   - Gli stub devono esporre `xbmc.Monitor` (con `abortRequested()`, `waitForAbort()`), `xbmcgui.Dialog`, `xbmcgui.DialogProgress`, `xbmcgui.DialogProgressBG`, `xbmcgui.ListItem`, `xbmcvfs.translatePath` / `exists` / `File`.
2. **Test Suite Headless `pytest` (`tests/unit/`)**:
   - **Import & Path Hygiene**: verifica import di `core.*`, `platformcode.*`, `specials.*` su Python 3.11/3.12+ senza `ImportError` da `lib/reprlib` o `RuntimeError` da `js2py`.
   - **Contract Tests `Item`**: roundtrip `tourl()` ↔ `fromurl()`, `tojson()` ↔ `fromjson()`, `clone()`, `InfoLabels`.
   - **Contract & Timeout Tests `httptools` / `resolverdns`**: mock session/adapter, verifica che `timeout` non sia mai `None`/`0`, lock rilasciato su eccezione, TTL DNS dinamico, scrubbing cookie/token nei log.
   - **Dialog Safety Tests**: mock `DialogProgress*` che verifica `.close()` chiamato anche quando il corpo solleva `RuntimeError`.
   - **Security Tests**: path traversal in `sanitize_filename` / `validate_path` / `limpia_nombre_caracteres_especiales`, assenza `eval()` su file download corrotti.
   - **Service & Search Concurrency Tests**: cap `max_workers`, `update_lock` rilasciato su exit in `globalsearch`, `Monitor.waitForAbort()` non bloccante.
3. **Linting & CI Matrix**:
   - `ruff check` su `core/`, `platformcode/`, `specials/`, `service.py`, `default.py`, `channelselector.py`, `contextmenu.py`, `tests/`.
   - Nuovo workflow CI su `push`/`pull_request` con matrice Python `3.9`, `3.11`, `3.12` che esegue `ruff` + `pytest tests/unit`.
   - Mantenere `tests/test_generic.py` intatto per i test live on-demand sui canali.
