# ARCHITECTURE.md — Topologia, Flussi e ADR di Risanamento

## 1. Topologia Attuale dell'Addon
- **Entrypoints**:
  - `default.py`: plugin video (`xbmc.python.pluginsource`), inserisce `lib/` in `sys.path[0]` (`default.py:23`) e invoca `platformcode.launcher.run()`.
  - `service.py`: servizio persistente (`xbmc.service`, `start="login|startup"`), gestisce `AddonMonitor(xbmc.Monitor)`, `schedule` (`updaterCheck`, `get_ua_list`, `check_for_update`, `viewmodeMonitor`, `elementum_monitor`), migrazione DB e reload.
  - `contextmenu.py`: menu contestuale Kodi (`kodi.context.item`), carica dinamicamente i moduli da `platformcode/contextmenu/contextmenu.json`.
- **Core (`core/`)**: `item.py` (modello dati + serializzazione), `httptools.py` (HTTP + cookiejar + proxy CF), `resolverdns.py` (DoH + `CipherSuiteAdapter` + monkeypatch `urllib3.create_connection`), `servertools.py`, `channeltools.py`, `filetools.py`, `videolibrarytools.py`, `downloader.py`, `hlsdl.py`, `tmdb.py`, `tvdb.py`, `support.py`.
- **Platform (`platformcode/`)**: `launcher.py`, `platformtools.py` (`render_items`, `set_infolabels`, `play_video`, dialoghi), `config.py`, `logger.py`, `xbmc_videolibrary.py`, `updater.py`, `checkhost.py`, `recaptcha.py`.
- **Specials (`specials/`)**: `search.py`, `globalsearch.py`, `downloads.py`, `videolibrary.py`, `favorites.py`, `addonfavorites.py`, `news.py`, `setting.py`.
- **Plugin Estensibili**: `channels/` (58 `.py`, 57 `.json`) e `servers/` (127 `.py` incl. `debriders/`).
- **Vendored Libs (`lib/`)**: `requests`, `urllib3`, `cloudscraper` (v3.0.0), `js2py`, `future`/`past`/`reprlib`/`builtins`, `sqlitedict`, `unshortenit`.

## 2. Flusso Dati Principale (Navigation → Play / Download)
```mermaid
flowchart LR
    U[Kodi UI / sys.argv] --> D[default.py]
    D --> L[platformcode/launcher.py]
    L --> CS[channelselector.py]
    L --> CH[channels/*.py]
    CH --> SP[core/support.py & scrapertools.py]
    CH --> HTTP[core/httptools.py]
    HTTP --> DNS[core/resolverdns.py / DoH]
    HTTP --> CF[lib/cloudscraper / cf_proxy_list]
    L -->|findvideos| ST[core/servertools.py]
    ST --> SRV[servers/*.py]
    L -->|play| PT[platformcode/platformtools.py]
    PT -->|render/play| K[Kodi Player & InfoTagVideo]
    L -->|download| DL[specials/downloads.py]
    DL -->|HTTP| DLR[core/downloader.py]
    DL -->|HLS m3u8| HLS[core/hlsdl.py]
    SVC[service.py / AddonMonitor] -->|1s loop + schedule| VL[videolibrary / updater / viewmode]
```

## 3. Cause di Freeze, Crash e Degrado Rilevate Empiricamente
1. **Shadowing `stdlib` via `sys.path.insert(0, librerias)` (`default.py:23`, `service.py:23`, `contextmenu.py:14`, `platformcode/contextmenu/tvshow_options.py:6`)**:
   - `lib/reprlib/__init__.py:7` (pacchetto Python-2 `python-future`) intercetta `import reprlib` da stdlib `collections` su Python 3, causando `ImportError` immediato in ambiente Python 3 puro.
2. **`js2py` rotto su Python 3.11/3.12+ (Kodi 21/22)**:
   - Verificato empiricamente: `lib/js2py/utils/injector.py:264` solleva `RuntimeError: Your python version made changes to the bytecode` su Python >= 3.12.
   - `lib/cloudscraper/__init__.py:135` imposta `interpreter='js2py'` come default; inoltre `servers/doodstream.py:4,144`, `servers/streamtape.py`, `servers/mystream.py` importano `js2py` direttamente.
3. **Chiamate HTTP senza timeout / timeout disabilitabile (`timeout=0 -> None`)**:
   - `core/httptools.py:60,329`: `httptools_timeout == 0` imposta `timeout=None` (attesa infinita).
   - `core/tvdb.py:411,432,537,597,674,731,812,881,918,1007,1012` (11 chiamate `requests.get/post` senza `timeout`).
   - `platformcode/checkhost.py:106` (`requests.head` senza `timeout`, eseguito in `service.py:531` all'avvio).
   - `platformcode/updater.py:39,87` (`urllib.urlopen` senza `timeout` dentro loop retry 10x con `xbmc.sleep(1000)`).
   - `core/downloader.py:277,286,405`, `core/downloadtools.py:695`, `core/support.py:191,1100,1691`, `specials/addonfavorites.py:446`, `channels/justwatch.py:97`, `channels/mediasetplay.py:243,321,344`, `channels/raiplay.py:59`: chiamate dirette senza timeout.
4. **Thread Pool senza cap (`max_workers=None`) & Sleep bloccanti**:
   - `specials/search.py:35` & `specials/globalsearch.py:35`: quando `thread_number == 0` (default in `resources/settings.xml:91`), `set_workers()` ritorna `None`; su Python 3.8+ `ThreadPoolExecutor(max_workers=None)` lancia fino a `min(32, cpu_count + 4)` thread simultanei su reti/DNS/DoH e `platformtools.py:400`, `core/support.py:120,1351,1528`, `core/servertools.py:752` fanno lo stesso senza cap.
   - `specials/globalsearch.py:159-162`: busy-wait loop `while len(self.searchActions) == lastLen:` con `# time.sleep(0.1)` commentato — **100% CPU spin** su un core durante il caricamento dei canali!
   - `service.py:354`: `xbmc.sleep(wait)` fino a 60s nel `__init__` di `AddonMonitor` prima di `super().__init__()`, ritardando la registrazione dei callback Kodi.
   - `service.py:542-559`: loop `schedule.run_pending()` ogni 1s con `viewmodeMonitor` + `elementum_monitor` (`service.py:455-456`), che leggono `Container.FolderPath`, `Item().fromurl(...)` e SQLite/HTTP ogni secondo quando lo screensaver è spento.
5. **Dialoghi non protetti da `try...finally` & API Kodi deprecate**:
   - 20+ occorrenze di `dialog_progress`/`dialog_progress_bg` senza `try...finally` (`specials/search.py:200,254,301`, `specials/news.py:245`, `core/videolibrarytools.py:124,632`, `core/downloadtools.py:274,523`, `core/filetools.py:304,345,365,393,400`, `platformcode/platformtools.py:1291`, `platformcode/download_and_play.py:39`, `service.py:134`, ecc.): se un'eccezione interrompe il flusso, il dialogo modale resta aperto bloccando la UI Kodi.
   - `platformcode/platformtools.py:626,628` e `channels/accuradio.py:66` usano `listitem.setInfo("video", ...)` (deprecato in Kodi 20+, rimosso/warned nei futuri Kodi 22+ a favore di `ListItem.getVideoInfoTag()`).
   - `xbmc.translatePath` patchato a runtime in `default.py:13`, `service.py:18`, `contextmenu.py:5` invece di usare un helper centralizzato `xbmcvfs.translatePath`.

## 4. Architecture Decision Records (ADR)
- **ADR-001 (Path Precedence)**: sostituire `sys.path.insert(0, librerias)` con `sys.path.append(librerias)` (o rimuovere i pacchetti Python-2 `reprlib/`, `builtins/`, `future/`, `past/`, `concurrent_py2/` dal path prioritario) così la stdlib Python 3 non viene mai oscurata.
- **ADR-002 (Timeout & Concurrency Budget)**: nessun HTTP senza `timeout=(connect, read)` di default (es. `(5, 10)` o setting utente clamped `>= 1s`). Tutti i `ThreadPoolExecutor` limitati da helper centralizzato `get_max_workers(cap=8)`.
- **ADR-003 (JS / Cloudflare Isolation)**: disabilitare `js2py` come fallback automatico in Python 3.11+ o sostituirlo dove banale con parsing regex/stdlib; introdurre adapter sicuro in `core/` per evitare crash a import-time.
- **ADR-004 (Dialog Context Manager)**: introdurre un context manager `progress_dialog(...)` in `platformcode/platformtools.py` che garantisca `.close()` nel `finally` su ogni utilizzo nuovo o migrato.
- **ADR-005 (Kodi 20–22 Compatibility Layer)**: wrapper unico per `translate_path` (`xbmcvfs.translatePath` con fallback) e `set_infolabels` compatibile sia con `getVideoInfoTag()` (Kodi 20+) che con `setInfo()` (Kodi 19).
