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
  - `AddonMonitor.__init__()` chiama `super(AddonMonitor, self).__init__()` in testa; eventuali attese di avvio (`update_wait`) usano `self.waitForAbort(wait / 1000.0)` invece di `xbmc.sleep()`, interrompendo immediatamente se `abortRequested()` è `True`.
  - Il loop di servizio (`run_service(monitor=...)`) controlla `monitor.abortRequested()` prima di ogni iterazione e usa `monitor.waitForAbort(1)`, uscendo immediatamente su abort con `join_threads(timeout=...)` limitato e `db.close()`.
  - I loop di attesa/polling in `platformcode/` e ricerca globale usano un'unica istanza `xbmc.Monitor()` e `monitor.waitForAbort(seconds)` invece di `time.sleep()`/`xbmc.sleep()`.
- **Ciclo di Vita `DialogProgress` / `DialogProgressBG`**:
  - Ogni `DialogProgress` / `DialogProgressBG` (incluso tramite `platformtools.progress_dialog(heading, message="", background=False)`) garantisce `.close()` in `try...finally` su uscita normale, cancellazione o eccezione.
  - `platformtools.handle_wait(time_to_wait, title, text)` gestisce `time_to_wait <= 0` senza `ZeroDivisionError`, usa `monitor.waitForAbort(1)` e chiude il dialogo in `try...finally`.
- **Limite Worker Concorrenti & Lock Safety**:
  - `set_workers()` in `specials/search.py` e `specials/globalsearch.py` non restituisce mai `None` né valori illimitati: `MAX_SEARCH_WORKERS = 8`; se `thread_number` è assente o `<= 0` usa `min(8, (os.cpu_count() or 2) + 2)`, altrimenti `min(8, max(1, int(thread_number)))`.
  - Tutti i `ThreadPoolExecutor` in `platformcode/` usano `max_workers` esplicito e limitato (`<= 8`).
  - `specials/globalsearch.py`: `getActions()` non esegue busy-wait (usa `threading.Condition`), e `update_lock` è sempre acquisito con `with update_lock:` (nessun deadlock su `self.exit`).
