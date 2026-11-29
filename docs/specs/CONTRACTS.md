# CONTRACTS.md — Contratti Minimi Congelati

Qualsiasi modifica a `core/`, `platformcode/`, `channels/`, `servers/`, `specials/` deve rispettare questi contratti invarianti.

## 1. Contratto `Item` (`core/item.py`)
- **Campi core**: `title: str`, `channel: str`, `action: str`, `url: str`, `thumbnail: str`, `fanart: str`, `plot: str`, `folder: bool` (default `True`), `category: str`, `server: str`, `quality: str`, `language: str`, `infoLabels: InfoLabels(dict)`, `context: list|str`.
- **Alias sincronizzati in `Item.__setattr__` / `__getattr__` (`core/item.py:166-282`)**:
  - `contentTitle` ↔ `infoLabels['title']`
  - `contentSerieName` / `show` ↔ `infoLabels['tvshowtitle']`
  - `contentType` ↔ `infoLabels['mediatype']` (`list`, `movie`, `tvshow`, `season`, `episode`, `music`, `undefined`)
  - `contentSeason` ↔ `infoLabels['season']` (coerced `int`)
  - `contentEpisodeNumber` ↔ `infoLabels['episode']` (coerced `int`)
  - `contentPlot` / `plot` ↔ `infoLabels['plot']`
  - `year` ↔ `infoLabels['year']`
- **Serializzazione invariante**:
  - `item.tourl()` → URL-quoted base64 JSON UTF-8 (`core/item.py:345-356`).
  - `Item().fromurl(s)` → ripristina `Item` da base64 JSON o legacy `k=v&...` (`core/item.py:358-388`).
  - `item.tojson()` / `Item().fromjson()` → JSON UTF-8 per `.nfo`, preferiti e coda download.
  - `item.clone(**kwargs)` → deep copy con aggiornamento campi e `InfoLabels` (`core/item.py:438-451`).

## 2. Contratto HTTP (`core/httptools.py`)
- **Firma**: `httptools.downloadpage(url: str, **opt) -> HTTPResponse`
- **Oggetto di ritorno `HTTPResponse`** (`core/httptools.py:264-270,402,467`):
  - `success: bool` (`True` se HTTP 200; su errore rete `False`)
  - `code: int | str` (status code HTTP o traceback/errore in caso di eccezione; target refactoring: `int` HTTP status o `0` su errore di rete, con dettaglio in `error: str`)
  - `url: str` (URL finale dopo redirect, se disponibile)
  - `data: str` (corpo decodificato UTF-8/ISO-8859-1, `""` se assente)
  - `json: dict` (JSON parsato o `{}` se non valido)
  - `headers: dict` (response headers)
  - `cookies: RequestsCookieJar`
- **Policy Timeout & Redirect (Target congelato)**:
  - Default connect/read timeout: `> 0` sempre obbligatorio come tupla `(connect, read)`. `httptools_timeout == 0`, `timeout=0` o `timeout=None` NON devono tradursi in `timeout=None`; valore minimo clamped: `1s`, default `5s` -> `(5, 5)`, connect capped a `5s` su timeout scalari maggiori (es. `10` -> `(5, 10)`), massimo consigliato per UI `15s`.
  - Max redirect: `max_redirects` limitato a default `5` (configurabile via `opt['max_redirects']`) per `GET`/`HEAD`/`POST`, con rilevamento loop e fallimento esplicito (`success=False`, `code=0`) al superamento.
  - Nessuna chiamata `requests.*` o `urllib.request.urlopen` diretta in `core/`, `platformcode/`, `specials/` senza parametro `timeout` esplicito.
- **Policy Circuit Breaker (Target Milestone 1/2/3)**:
  - Chiave: `(host, service_type)` (in `httptools` default `service_type='http'`).
  - Soglia apertura: `N = 3` failure consecutivi di rete/timeout/redirect o HTTP `5xx`/`429` entro finestra mobile `60s`.
  - Stato `OPEN`: cooldown configurabile (default `120s`), fallimento rapido (`success=False`, `code=0`, `error='E_CIRCUIT_OPEN: ...'`, senza attendere timeout).
  - Stato `HALF-OPEN`: 1 sonda ammessa allo scadere del cooldown; successo chiude il circuito, fallimento riapre per il cooldown configurato.

## 3. Contratto Canali (`channels/<name>.py` + `<name>.json`)
- **Metadata JSON (`channels/<name>.json`)**: richiede `id`, `name`, `active` (bool), `language` (list), `categories` (list). Opzionali: `tiny` (bool), `include_in_global_search` (bool), `settings` (list), `not_active`, `default_off`.
- **Entrypoint obbligatori**:
  - `mainlist(item: Item) -> list[Item]`
  - Ogni action richiamata dai menu (`peliculas`, `serietv`, `episodios`, `findvideos`, `newest`, `search`, `play`) deve restituire `list[Item]` (o `[]` su assenza risultati / errore gestito, mai `None`).
- **Contratto `search(item: Item, texto: str) -> list[Item]`**: usato da `specials/search.py` e `specials/globalsearch.py`; deve essere thread-safe (niente mutazioni globali non protette) e rispettare i timeout HTTP.
- **Contratto `play(item: Item) -> list[Item] | list[list[str, str]]`**: restituisce lista di `Item` risolvibili oppure lista di coppie `[label, url]`.

## 4. Contratto Server (`servers/<name>.py` + `<name>.json`)
- **Metadata JSON (`servers/<name>.json`)**: richiede `id`, `name`, `active` (bool), `free` (bool), `premium` (list), `find_videos.patterns` (list di `{pattern, url}`).
- **Funzioni**:
  - `test_video_exists(page_url: str) -> tuple[bool, str]`: `(True, "")` se disponibile, `(False, msg_errore_utente)` se rimosso/non valido.
  - `get_video_url(page_url: str, premium: bool=False, user: str="", password: str="", video_password: str="") -> list[list[str, str]]`: lista di `[descrizione_qualità, url_diretto_o_kodi_headers]`, `[]` su fallimento.
- **Vincolo Python 3.11+**: i server non devono fallire a import-time se `js2py` non è supportato dalla versione Python corrente (lazy import o fallback gestito).

## 5. Codici Errore Standardizzati (Target `core/`)
| Codice | Significato | Azione UI / Caller |
| :--- | :--- | :--- |
| `E_NET_TIMEOUT` | Timeout rete/DNS | Notifica breve / retry o circuit breaker |
| `E_NET_HTTP` | Status HTTP `>= 400` / CF block | Fallback proxy o messaggio canale non raggiungibile |
| `E_CIRCUIT_OPEN` | Host temporaneamente isolato | Skip rapido senza bloccare thread |
| `E_PARSE_EMPTY` | Scraping ha restituito 0 match inattesi | Log diagnostico + `[]` |
| `E_JS_UNSUPPORTED` | `js2py`/runtime JS non disponibile su Python 3.12+ | Messaggio "Server non compatibile" invece di crash |
| `E_PATH_INVALID` | Path download non valido / traversal rilevato | Blocco scrittura + errore azionabile |

## 6. Contratto Zero Freeze UI & Background (Milestone 2: `service.py`, `platformcode/`, Ricerca Globale)
- **Lifecycle `service.py` & `xbmc.Monitor`**:
  - `AddonMonitor.__init__()` chiama `super(AddonMonitor, self).__init__()` in testa; eventuali attese di avvio (`update_wait`) usano `self.waitForAbort(wait / 1000.0)` invece di `xbmc.sleep()`, interrompendo immediatamente se `abortRequested()` è `True`. `scheduleUpdater()` e `onSettingsChanged()` applicano fallback numerici sicuri (`addon_update_timer` default `1`, `everyday_delay` default `0`) quando `config.get_setting()` restituisce `None` o valori non validi.
  - Il loop di servizio (`run_service(monitor=...)`) controlla `monitor.abortRequested()` prima di ogni iterazione e usa `monitor.waitForAbort(1)`, uscendo immediatamente su abort con `join_threads(timeout=...)` limitato e `db.close()`.
  - I loop di attesa/polling in `platformcode/` e ricerca globale usano un'unica istanza `xbmc.Monitor()` e `monitor.waitForAbort(seconds)` invece di `time.sleep()`/`xbmc.sleep()`.
- **Ciclo di Vita `DialogProgress` / `DialogProgressBG`**:
  - Ogni `DialogProgress` / `DialogProgressBG` (incluso tramite `platformtools.progress_dialog(heading, message="", background=False)`) garantisce `.close()` in `try...finally` su uscita normale, cancellazione o eccezione.
  - `platformtools.handle_wait(time_to_wait, title, text)` gestisce `time_to_wait <= 0` senza `ZeroDivisionError`, usa `monitor.waitForAbort(1)` e chiude il dialogo in `try...finally`.
- **Limite Worker Concorrenti & Lock Safety**:
  - `set_workers()` in `specials/search.py` e `specials/globalsearch.py` non restituisce mai `None` né valori illimitati: `MAX_SEARCH_WORKERS = 8`; se `thread_number` è assente o `<= 0` usa `min(8, (os.cpu_count() or 2) + 2)`, altrimenti `min(8, max(1, int(thread_number)))`.
  - Tutti i `ThreadPoolExecutor` in `platformcode/` usano `max_workers` esplicito e limitato (`<= 8`).
  - `specials/globalsearch.py`: `getActions()` non esegue busy-wait (usa `threading.Condition`), e `update_lock` è sempre acquisito con `with update_lock:` (nessun deadlock su `self.exit`). `timer()` non svuota `self.channels` mentre `search()` o la UI sono attivi; `update()`, `onAction()` e `onClick()` leggono e aggiornano i `ListItem` dal backing array `self.channels` con controllo di bounds (`0 <= idx < len(self.channels)`) senza fare affidamento su `self.CHANNELS.getListItem()` dopo `reset()`/`addItems()`, e `setFocusId(RESULTS)` è invocato solo quando `self.RESULTS.size() > 0`.
  - `platformcode/launcher.py` (`showOnce()`): protetto da `_show_once_lock`; imposta `show_once=True` **prima** di invocare `ask_set_content(silent=False)` e anche dopo il ripristino di `settings.xml` vuoto/corrotto per evitare prompt ripetuti da chiamate concorrenti.
  - `platformcode/xbmc_videolibrary.py` (`set_content()`): seleziona lo scraper disponibile in modo sicuro (fallback su lista/dialog senza `ValueError`) e tratta `addon_data/<scraper>/settings.xml` assente su Kodi 20–22 come `strSettings=""` invece di fallire con errore `80024`.
  - `platformcode/updater.py` & `resources/settings.xml`: `addon_update_enabled` ha default `"false"`; `updater.check(background=True)` usa `timeout` esplicito su `urlopen` e, se `calcCurrHash(background=True)` non trova il commit su `master` (build locale/UAT), non sovrascrive l'addon con `updateFromZip()`.
  - `specials/news.py`: `get_newest()` verifica `callable(getattr(modulo, 'newest', None))` prima di invocare `modulo.newest(categoria)` (evitando `AttributeError` su canali senza `newest()`, es. `altadefinizioneclick`); `novedades()` evita `ZeroDivisionError` quando tutti i thread terminano prima dell'attesa (`t = float(100) / len(pendent) if pendent else 0`), chiude `progreso` in `try...finally` in tutti i rami (incluso `any_active=False` o eccezioni), aggiorna `progreso` per TMDB solo se `mode == 'normal'` e usa `xbmc.Monitor().waitForAbort()` invece di `time.sleep()`.
  - `core/tmdb.py`: `__search()` con zero risultati (`not results`) registra a livello `logger.debug` anziché `logger.error` per evitare log flood di falsi errori.

## 7. Contratto Runtime, Compatibilità Kodi 20–22 & HLS (Milestone 3)
- **Wrapper `js2py` & `cloudscraper` (`core/js_runtime.py`)**:
  - `eval_js(code, bindings=None, timeout=5.0, execute_only=False)`: lazy-import `lib.js2py` (solo se compatibile con il runtime Python corrente, chiamando `js2py.disable_pyimport()`), eseguito in thread daemon con timeout obbligatorio (`> 0`, default `5.0s`). Solleva `JSRuntimeError(code='E_JS_UNSUPPORTED' | 'E_NET_TIMEOUT' | 'E_JS_EVAL')` su runtime non compatibile, timeout o errore JS.
  - `create_cloudscraper_session(interpreter=None, fallback_to_requests=True, **kwargs)`: lazy-import `lib.cloudscraper`, seleziona `'js2py'` solo se `is_js2py_available()` è `True`, altrimenti `'native'`, imposta `auto_refresh_on_403=False` di default e `lib/cloudscraper` rilascia sempre `current_concurrent_requests` in `finally` dopo `perform_request()` (nessun self-deadlock su retry 403); se `create_scraper()` fallisce e `fallback_to_requests=True`, restituisce una `requests.Session()` configurata invece di crashare.
  - I server (`servers/doodstream.py`, `servers/streamtape.py`, `servers/mystream.py`, `servers/uptobox.py`, `servers/hdmario.py`, `servers/vidxgo.py`) non importano `js2py` o `cloudscraper` a top-level; `hdmario.py` usa `lib/jsunpack.py` pure-Python; `vidxgo._vidxgo_resolve()` usa timeout tupla `(connect, read)`, controlla `Monitor.abortRequested()` e rispetta un budget massimo (`<= 15s`).
  - Path hygiene: tutti gli entrypoint (`default.py`, `contextmenu.py`, `platformcode/contextmenu/*.py`) usano `sys.path.append(librerias)` per evitare shadowing della stdlib (`reprlib`, `collections`).
- **Compatibilità Kodi 20–22 (`platformcode/`, `contextmenu.py`)**:
  - `xbmcvfs.translatePath` / `xbmcvfs.validatePath` / `xbmcvfs.makeLegalFilename` (con fallback `getattr(xbmc, ...)` per Kodi < 19) invece di chiamare direttamente API `xbmc.*` rimosse su Kodi 20+.
  - `platformtools.set_infolabels(listitem, item, player=False)` & cast: su Kodi >= 20 (`num_version >= 20` e `hasattr(listitem, 'getVideoInfoTag')`) popola `listitem.getVideoInfoTag()` (incluso `setCast([xbmc.Actor(...)])`); su Kodi < 20 mantiene fallback `listitem.setInfo("video", ...)` / `listitem.setCast(...)`.
  - `config.get_platform(True)` gestisce versioni fino a Kodi 22+ senza `AttributeError`.
- **Download HLS & Sanitizzazione Nomi File (`core/filetools.py`, `core/downloadtools.py`, `core/hlsdl.py`, `specials/downloads.py`)**:
  - `filetools.sanitize_filename(name)` rimuove `/\:*?"<>|`, caratteri di controllo e sequenze `..`, garantendo un singolo nome file sicuro; `filetools.safe_join(base_dir, *parts)` verifica il confinamento dentro `base_dir` (`ValueError('E_PATH_INVALID: ...')` su path traversal).
  - `core/downloadtools.py`: `limpia_nombre_caracteres_especiales()` e `limpia_nombre_sin_acentos()` completano l'intero loop prima di restituire la stringa.
  - `core/hlsdl.py` e `specials/downloads.py`: download segmenti con `stream=True`, `timeout=(5, chunk_timeout)` e lettura a chunk con controllo cancellazione; supporto cancellazione pulita da UI (`is_canceled` / `DialogProgress` / `Monitor.abortRequested()`) sia per `ffmpeg` che per il downloader Python, restituendo stato `STATUS_CODES.canceled` senza lasciare dialog aperti.

## 8. Contratto Security Hardening, Health-Check CLI & CI (Milestone 4)
- **Eliminazione `eval`/`exec` non confinati**:
  - `core/downloader.py`, `specials/tvmoviedb.py`, `servers/userload.py`, `servers/zippyshare.py` non usano `eval()`/`exec()` su dati serializzati o payload remoti (usano `json.loads` / `ast.literal_eval` o parser AST ristretto alle sole espressioni aritmetiche).
  - I caricamenti dinamici di canali/scraper (`core/scraper.py`, `core/videolibrarytools.py`, `specials/news.py`, `specials/videolibrary.py`) usano `importlib.import_module()` con validazione strict `^[a-zA-Z0-9_]+$` sul nome modulo invece di `exec("import ...")`.
- **SSL/TLS & Privacy dei Log**:
  - `core/httptools.py` mantiene `verify=True` come default e non sopprime globalmente `urllib3.exceptions.InsecureRequestWarning`.
  - `core/httptools.py` (`fill_fields_post()`) redige con `"[REDACTED]"` i cookie (`Cookies`) e gli header sensibili (`Authorization`, `Proxy-Authorization`, `Cookie`, `Set-Cookie`, `Px-Token`, `X-Api-Key`).
  - `platformcode/logger.py` espone `sanitize_log_text(text)` per mascherare cookie/token/credenziali prima dell'upload diagnostico in `specials/setting.py`.
- **Path Traversal & Confinamento**:
  - `core/filetools.py` (`validate_path()`) neutralizza segmenti `..`; `specials/downloads.py` usa `filetools.safe_join(DOWNLOAD_PATH, ...)` per tutti gli accessi basati su `item.downloadFilename` caricato da JSON.
- **CLI Health-Check Headless (`tools/health_check.py`)**:
  - Eseguibile offline senza Kodi installato (usa `tests/stubs/kodi_stubs.py` + blocco socket/rete opzionale default-ON), verifica integrità e schema di `channels.json`, `channels/*.json`, `servers/*.json`, tenta `importlib.import_module()` su `channels/` e `servers/`, e produce report JSON e Markdown dei moduli degradati.

## 9. Contratto Integrità & Concurrency `db.sqlite` (Milestone 6 — `C2-01`)
- **Wrapper `core.db` (`core/__init__.py`)**:
  - `nested_dict_sqlite` sincronizza `__missing__`, `__getitem__` e `close()` tramite `threading.RLock()` (iterazione sicura su `list(self.keys())`), prevenendo `RuntimeError: dictionary changed size during iteration` e `AttributeError` su connessioni chiuse da thread concorrenti.
  - Le tabelle di `db.sqlite` sono aperte con `journal_mode="WAL"` e `timeout=15`.
  - **Auto-recovery corruzione**: su `sqlite3.DatabaseError` in apertura tabella, il file corrotto (e gli eventuali sidecar `-wal`/`-shm`) viene spostato in quarantena (`<db>.corrupt.<ts>`) e il database viene ricreato pulito automaticamente senza crashare l'addon.
- **Motore `lib/sqlitedict.py` (`SqliteDict` / `SqliteMultithread`)**:
  - `sqlite3.connect()` riceve `timeout=self.timeout` esplicito ed esegue `PRAGMA busy_timeout` coerente e `PRAGMA synchronous=NORMAL` (mai `PRAGMA synchronous=OFF`). In caso di errore nei PRAGMA di avvio, chiude il descrittore `conn` prima di rilanciare.
  - Le operazioni `SqliteDict` (`__getitem__`, `__setitem__`, `__delitem__`, `__contains__`, `update`, `clear`, `commit`, `close`) sono protette da `RLock`; `__delitem__` usa `cache.pop(key, None)` senza `KeyError` su chiavi non ancora in cache RAM.
  - La cache in RAM `SqliteDict.cache` è limitata (`cache_max_size=256` default, FIFO/LRU via `OrderedDict`) per contenere il footprint memoria su Android TV Box low-RAM.

## 10. Contratto UI Modali, `busydialognocancel` & Loop `isPlaying()` (Milestone 7 — `C2-02`)
- **Chiusura garantita `busydialognocancel` (`specials/globalsearch.py`)**:
  - Ogni `busy(True)` in `SearchWindow.onClick()` e `SearchWindow.Close()` è protetto da `try...finally: busy(False)`; gli accessi a `getSelectedItem()` verificano `is not None` prima di leggere proprietà/label. `Close()` garantisce sempre `self.close()` anche su eccezione in `cancel()`/`join()`.
- **Attesa avvio player sempre limitata (`platformcode/platformtools.py`, `platformcode/infoplus.py`, `specials/trailertools.py`)**:
  - Nessun loop `while not is_playing():` / `while not xbmc.Player().isPlaying():` senza deadline esplicita (`time.monotonic() + timeout`) e `xbmc.Monitor().waitForAbort()` (niente `xbmc.sleep()` in `trailertools.Select.onAction`). Default: `timeout=5.0`s per `platformtools.fakeVideo()`, `timeout=10.0`s per avvio trailer in `infoplus.TrailerWindow` e `trailertools.Select`.
- **Uscita telecomando prioritaria in `WindowXMLDialog.onAction()`**:
  - `InfoWindow`, `infoplus.MainWindow`, `infoplus.SearchWindow`, `infoplus.TrailerWindow` controllano `action_id in (BACKSPACE, EXIT)` (`92`, `10`) **prima** di accedere a `getSelectedItem()`, e applicano null-check su `getSelectedItem()` per evitare `AttributeError` su liste vuote.
  - `platformtools.dialog_register` (`Register`) implementa `onAction()` per chiudersi su `BACKSPACE`/`EXIT` (`92`, `10`).

## 11. Contratto Persistenza Atomica, VFS FD Hygiene & Cookie I/O (Milestone 8 — `C2-03`)
- **`core/filetools.py`**:
  - `read()` chiude sempre `xbmcvfs.File` in `try...finally` (zero leak di file descriptor nei loop su canali/videoteca).
  - `write()` su percorsi locali in modalità sovrascrittura (`"w"`, `"wb"`) scrive su file temporaneo nella stessa directory (`<path>.<pid>.<tid>.tmp`), esegue `flush()` e sostituisce atomicamente con `os.replace(tmp, path)` (rimuovendo `.tmp` in caso di errore, preservando intatto il file originale). I percorsi VFS remoti (`smb://`, ecc.) mantengono il percorso VFS/Samba con chiusura garantita in `try...finally`.
- **`core/jsontools.py`**:
  - `check_to_backup()` controlla correttamente il valore booleano restituito da `filetools.write()` (`if not saved:`).
  - `get_node_from_file()` e `update_node()` su file JSON esistente non vuoto ma corrotto tentano il recovery da `<fname>.bk` se valido; in assenza di backup valido salvano il contenuto corrotto in `<fname>.bk` prima di sovrascrivere, evitando wipe silenziosi dei nodi preesistenti.
- **`core/httptools.py`**:
  - `save_cookies()` salva su file temporaneo nella stessa directory di `cookies_file` e sostituisce atomicamente con `os.replace()` dentro `with cookies_lock:` (pulizia `.tmp` in `except`).
  - `downloadpage()` invoca `save_cookies()` solo quando la risposta ha effettivamente introdotto/aggiornato cookie (`bool(req.cookies)` o header `Set-Cookie`), evitando riscritture sincrone inutili di `cookies.dat` su eMMC ad ogni richiesta HTTP.

## 12. Contratto Pipeline Playback, Resolver & AutoPlay (Milestone 9 — `C2-04`)
- **`core/servertools.py` (`resolve_video_urls_for_playing`)**:
  - `progreso` (`DialogProgress`/`DialogProgressBG`) è sempre chiuso in `try...finally`; nel loop sulle opzioni verifica `progreso.iscanceled()` interrompendo i tentativi residui.
  - `resolve_priority` applica fallback sicuro `int(config.get_setting("resolve_priority") or 0)` clamped agli indici validi.
  - Se l'import di `servers.<server>` fallisce, imposta `video_exists = False` (nessun accesso `None.get_video_url()`); gli import dei debrider (`servers.debriders.<opcion>`) sono protetti in `try...except`.
- **`core/autoplay.py` (`start`)**:
  - Non muta mai l'attributo di classe `Item.autoplay` (imposta `autoplay=True` solo sulle istanze `Item`).
  - Dopo `platformtools.play_video(..., autoplay=True)` attende l'avvio del player tramite `xbmc.Monitor().waitForAbort()` con timeout limitato (default `5.0s`), uscendo appena `platformtools.is_playing()` diventa `True` invece di valutare a `0ms`.
- **`platformcode/platformtools.py` (`play_video`, `get_video_seleccionado`)**:
  - `play_video()` copia `httptools.default_headers.copy()` e non lascia mai `httptools.default_headers['Referer']` mutato al termine della chiamata.
  - Su fallimento `install_inputstream()` in modalità `strm=True`, invoca `xbmcplugin.setResolvedUrl(int(sys.argv[1]), False, xlistitem)` prima di uscire.
  - `get_video_seleccionado()` controlla `0 <= seleccion < len(video_urls)` anche per i flag `mpd`/`hls` (nessun `IndexError` OOB).
- **`platformcode/xbmc_videolibrary.py` (`mark_auto_as_watched`, `next_ep`, `NextDialog`)**:
  - `mark_as_watched_subThread` viene avviato con `daemon=True`, applica safe-cast su `watched_setting`, `next_ep`, `next_ep_type`, `next_ep_seconds`, chiude `db.close()` in `try...finally` e invoca `platformtools.serverWindow()` solo se `itemlist` è non vuoto e `not monitor.abortRequested()`.
  - `NextDialog` riceve `info_path` via kwarg (con fallback al path di `next_ep`) e chiude il file `.nfo` in `try...finally`.

## 13. Contratto Stato Globale Concorrente & Risorse Low-RAM (Milestone 10 — `C2-05`)
- **`core/resolverdns.py`**:
  - `_resolve()` e `write_to_cache()` usano `datetime.datetime.now()` dinamico (nessun `current_date` congelato a import-time), garantendo scadenza TTL `> 1h` anche nel servizio persistente `service.py`.
  - `CipherSuiteAdapter.send()` esegue al massimo 1 flush DNS (`flushedDns=True`) e al fallimento successivo rilancia l'eccezione originale (mai ritorno implicito `None`).
- **`core/tmdb.py`**:
  - `otmdb_global` è isolato per thread via `threading.local()` in `set_infoLabels_item()` e `find_and_set_infoLabels()`.
  - `_TMDB_THREADS` è limitato da `min(8, max(1, ...))`.
- **`core/httptools.py` & `core/servertools.py` (`check_video_link`, `check_list_links`)**:
  - `httptools` espone `scoped_timeout(timeout)` basato su `threading.local()`, usato da `servertools.check_video_link()` al posto della mutazione globale di `HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT`.
  - Tutti i `ThreadPoolExecutor` in `core/servertools.py`, `core/support.py` e `specials/videolibrary.py` hanno `max_workers` esplicito e limitato `<= 8`.
- **`core/item.py` (`tourl`) & `core/support.py` (`vttToSrt`)**:
  - `Item.tourl()` serializza in JSON compatto (`separators=(",", ":")`) compatibile con `Item().fromurl()`.
  - `support.vttToSrt()` usa matching lineare `[^\n]*\n` sulle cue VTT (zero backtracking esponenziale / ReDoS).
