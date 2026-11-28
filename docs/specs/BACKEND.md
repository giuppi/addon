# BACKEND.md — Piano Tecnico (`core/`, `service.py`, `specials/`, `channels/`, `servers/`, `lib/`)

## 1. Entrypoints & `lib/` Path Hygiene (`default.py`, `service.py`, `contextmenu.py`)
- **Problema osservato**: `sys.path.insert(0, librerias)` (`default.py:23`, `service.py:23`, `contextmenu.py:14`, `platformcode/contextmenu/tvshow_options.py:6`) antepone `lib/` alla stdlib Python 3. Su Python 3.x, `lib/reprlib/__init__.py:7` solleva `ImportError` durante `import collections`.
- **Piano**:
  1. Usare `sys.path.append(librerias)` oppure posizionare `lib/` dopo i percorsi stdlib, verificando che `requests`/`urllib3` di sistema o vendored vengano risolti senza shadowing della stdlib (`reprlib`, `builtins`, `future`, `past`).
  2. Rimuovere progressivamente import legacy Python 2 (`past.utils.old_div`, `future.standard_library`, `concurrent_py2`).

## 2. Rete, Timeout & DNS (`core/httptools.py`, `core/resolverdns.py`, `core/tvdb.py`)
- **`core/httptools.py`**:
  - Eliminare `timeout=None` quando `httptools_timeout == 0` (`core/httptools.py:60,329`): imporre un timeout minimo di sicurezza (`max(1, int(val))`) con default `5s` e tuple `(connect_timeout, read_timeout)` per evitare hang DNS/TCP.
  - Lock cookie thread-safe con `with cookies_lock:` in `load_cookies()` (`core/httptools.py:130-139`) e `save_cookies()` (`core/httptools.py:143-147`) — oggi `acquire()`/`release()` non sono in `try...finally`, quindi un'eccezione lascia `cookies_lock` bloccato in deadlock permanente.
  - Chiudere il file handle aperto in `opt['file']` (`core/httptools.py:357`) e `open(UserAgentPath)` (`core/httptools.py:161`).
  - Aggiungere `timeout` esplicito a tutte le chiamate dirette in `core/tvdb.py` (11 occorrenze: `411,432,537,597,674,731,812,881,918,1007,1012`), `core/downloader.py:277,286,405`, `core/downloadtools.py:695`, `core/support.py:191,1100,1691`, `platformcode/checkhost.py:106`, `platformcode/updater.py:39,87`, `specials/addonfavorites.py:446`.
- **`core/resolverdns.py`**:
  - `current_date` è valutato una sola volta all'import (`core/resolverdns.py:103`)! Il TTL di 1 ora della cache DNS (`core/resolverdns.py:142`) confronta `current_date` statico contro `cache.get('datetime')`, rendendo la scadenza cache rotta nei processi longevi come `service.py`. Sostituire con `datetime.datetime.now()` dinamico in `_resolve()`.
  - Proteggere `conn.close()` in `wire_query()` (`core/resolverdns.py:79-91`) con `with`/context manager o `try...finally`.

## 3. Service Lifecycle & Concurrency (`service.py`, `specials/search.py`, `specials/globalsearch.py`)
- **`service.py`**:
  - In `AddonMonitor.__init__()` (`service.py:339-358`): `xbmc.sleep(wait)` (fino a 60s, riga 354) e `updaterCheck()` / `get_ua_list()` vengono eseguiti *prima* di `super(AddonMonitor, self).__init__()`. Spostare `super().__init__()` in testa, sostituire `xbmc.sleep(wait)` con attesa cooperativa `self.waitForAbort(wait / 1000.0)` su thread o dopo init, ed evitare chiamate di rete sincrone nel costruttore.
  - Sostituire `threading.Thread` ad-hoc in `check_for_update` / `test_conn` con un executor bounded o thread daemon tracciati con timeout al `join_threads()` (`service.py:329-335` oggi fa `th.join()` senza timeout, rischiando hang allo shutdown di Kodi).
  - `check_for_update()` (`service.py:134,269,280-281`): proteggere `p_dialog` in `try...finally` e gestire `len(show_list) == 0` evitando `t` non inizializzata se un ramo dovesse accedervi.
- **`specials/globalsearch.py` & `specials/search.py`**:
  - **Bug critico CPU 100%**: `specials/globalsearch.py:159-162` ha `# time.sleep(0.1)` commentato in un busy-wait `while len(self.searchActions) == lastLen:`. Sostituire con `threading.Condition` / `queue.Queue` o attesa non-busy.
  - `set_workers()` (`specials/search.py:35`, `specials/globalsearch.py:35`): se `thread_number == 0`, restituire un cap esplicito (es. `min(8, (os.cpu_count() or 2) + 2)`) invece di `None`.
  - `update_lock` in `specials/globalsearch.py:442-445`: se `self.exit` è `True`, ritorna prima di rilasciare `update_lock.release()` -> **deadlock garantito** alla chiusura della finestra! Usare `with update_lock:`.

## 4. Download & HLS (`core/downloader.py`, `core/downloadtools.py`, `core/hlsdl.py`, `specials/downloads.py`)
- Correggere `core/downloadtools.py:74-90` (`return s` indentato dentro il ciclo `for` in `limpia_nombre_caracteres_especiales` e `limpia_nombre_sin_acentos`).
- Unificare la sanitizzazione filename/path prima di scrivere in `DOWNLOAD_PATH` e `DOWNLOAD_LIST_PATH` (`specials/downloads.py:1032,1115,1139,1171-1172`).
- In `core/hlsdl.py`: `ffmpeg` execution e segment worker pool già limitato (`WORKERS = 6`), verificare chiusura certa di `_ProgressWithPct` (`core/hlsdl.py:47-86`) in `try...finally`.

## 5. `lib/` & `servers/` (Compatibilità Python 3.11/3.12+)
- `lib/js2py` (`lib/js2py/utils/injector.py:264`) fallisce su Python 3.12+ per modifiche al bytecode.
- `lib/cloudscraper/__init__.py:135` usa `interpreter='js2py'` come default; `servers/doodstream.py:4,144`, `servers/streamtape.py`, `servers/mystream.py` usano `js2py` direttamente.
- Strategia (`[PONYTAIL-GATE]`): non scrivere un engine JS custom; isolare l'import `js2py` con fallback pulito (`E_JS_UNSUPPORTED`), valutare `nodejs`/`quickjs` o `native` interpreter di `cloudscraper` dove sufficiente, e sostituire i pattern JS semplici nei server critici con parser/regex Python puri.
