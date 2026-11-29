# AUDIT_CYCLE2.md — Scansione Profonda Post-Milestone 5 & Top-5 Priorità (Milestone 6 → 10)

- **Data audit**: 2026-11-29 (commit base `78ba6e12`, post Milestone 0–5 e hotfix UAT Android TV Box)
- **Modalità**: Read-only audit su `default.py`, `service.py`, `channelselector.py`, `contextmenu.py`, `core/`, `platformcode/`, `specials/`, `channels/`, `servers/`, `lib/` lungo i 5 assi (UI/WindowXML, Stato Globale/Concurrency, Performance Low-RAM, Persistenza Atomica, Pipeline Playback/Resolver).
- **Anti-duplicazione**: verificato `git log -n 25 --oneline` + `STATE.md` + `CONTRACTS.md` + `SECURITY.md`. Nessun problema già chiuso nelle Milestone 1–5 è stato riproposto (eccezione mirata: `core/resolverdns.py` — citato nel riepilogo Milestone 1 ma verificato via `git log` mai modificato dal commit `fcce5098`, quindi tuttora affetto da `current_date` congelato a import-time e `send() -> None`).
- **Formula di prioritizzazione**: `Priorità = (Rischio Freeze/Crash/Corruzione [1-10] × Frequenza d'uso reale [1-10]) / Complessità del fix [1-10]`.

---

## Matrice di Prioritizzazione (Top 5 Selezionati)

| Ordine | ID | Sev | Assi | Rischio | Freq | Compl. | Score | Milestone Target |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| 1 | **C2-01** | **P0** | Asse 2, Asse 4 | 10 | 10 | 3 | **33.3** | Milestone 6 — SQLite `db.sqlite` WAL, Lock & Bounded Cache |
| 2 | **C2-02** | **P0** | Asse 1 | 10 | 9 | 3 | **30.0** | Milestone 7 — UI Modal Escape, `busy()` Guards & Bounded Player Wait |
| 3 | **C2-03** | **P0** | Asse 4, Asse 3 | 9 | 10 | 3 | **30.0** | Milestone 8 — Atomic Persistence, VFS FD Hygiene & Cookie I/O Throttle |
| 4 | **C2-04** | **P0** | Asse 5 | 9 | 9 | 3 | **27.0** | Milestone 9 — Playback/Resolver Cleanup, AutoPlay & Watched Tracker |
| 5 | **C2-05** | **P1** | Asse 2, Asse 3 | 8 | 9 | 3 | **24.0** | Milestone 10 — Thread-Safe Globals, DoH TTL/Errors & Low-RAM Caps |

---

## Schede Dettagliate Top-5

### C2-01 — Corruzione, Lock Contention e Race Condition su `db.sqlite` (`SqliteDict`)
- **Severità**: **P0** | **Assi**: Asse 2 (Stato Globale / Race Condition) + Asse 4 (Persistenza & Integrità)
- **Evidenza Reale**:
  - `core/__init__.py:20-34` (`nested_dict_sqlite.__missing__`, `nested_dict_sqlite.close`, `db`): wrapper `defaultdict` privo di lock. `close()` itera `for key in self.keys(): self[key].close(); self.clear()` mentre altri thread dello stesso processo (`platformcode/platformtools.py:378,401` in `render_items` con 8 thread su `db['viewed']`, `core/tmdb.py:155,174` con 10 thread su `db['tmdb_cache']`, `core/resolverdns.py:139,182` su `db['dnscache']`, `platformcode/xbmc_videolibrary.py:112,117-119`) leggono/scrivono su `db[...]` → `RuntimeError: dictionary changed size during iteration` o `AttributeError: 'NoneType' object has no attribute 'select_one'` su connessione già chiusa.
  - `lib/sqlitedict.py:111-112, 420-434` (`SqliteDict.__init__`, `SqliteMultithread.run`): `db.sqlite` viene aperto in `journal_mode="DELETE"` (un writer blocca tutti i reader cross-processo tra `service.py:435-440` e `default.py`), `self.timeout` non è nemmeno passato a `sqlite3.connect()` (resta il default 5s → `OperationalError: database is locked`) e riga 434 esegue **`PRAGMA synchronous=OFF`** (nessun `fsync`, massima esposizione a corruzione `database disk image is malformed` senza recovery automatico).
  - `lib/sqlitedict.py:175, 255-275`: `self.cache = {}` è una cache in RAM senza limite massimo né eviction: nel processo persistente `service.py` (attivo giorni/settimane su Android TV Box) cresce indefinitamente con ogni record letto da `tmdb_cache`/`dnscache`.
- **Scenario di Fallimento Reale**:
  - Su Android TV Box / Fire Stick, mentre `service.py` aggiorna `db['OnPlay']` o `db['dnscache']`/`db['tmdb_cache']` in background e l'utente naviga un catalogo (8 thread su `db['viewed']` + `db.close()` a `platformtools.py:437`), si verificano `OperationalError: database is locked` o `RuntimeError`/`AttributeError` casuali; in caso di OOM-kill o stacco corrente durante una scrittura con `PRAGMA synchronous=OFF`, `db.sqlite` si corrompe permanentemente bloccando DoH, TMDB, resume playback e tracciamento visti finché l'utente non cancella manualmente i dati addon.
- **Fix Chirurgico Proposto (`[PONYTAIL-GATE]`)**:
  1. In `core/__init__.py`: aggiungere un `threading.RLock()` interno a `nested_dict_sqlite` per sincronizzare `__missing__`, accessi e `close()` (iterando su `list(self.keys())`); aprire `SqliteDict(db_name, table, 'c', True, journal_mode='WAL', timeout=15)`; aggiungere helper di recovery su `sqlite3.DatabaseError` (rinomina `db.sqlite` → `db.sqlite.corrupt.<ts>` e ricrea DB pulito).
  2. In `lib/sqlitedict.py`: passare `timeout=self.timeout` a `sqlite3.connect()`, usare `PRAGMA synchronous=NORMAL` e `PRAGMA busy_timeout=15000` (invece di `synchronous=OFF`), e limitare `self.cache` (cap FIFO/LRU a 256 entry via `OrderedDict`).
- **Test di Riproduzione (`[SUPERPOWERS-GATE]` — RED → GREEN)**:
  - `tests/unit/test_milestone6_sqlite_integrity.py`:
    1. `test_nested_dict_sqlite_concurrent_access_and_close_no_race`: 8 thread leggono/scrivono su tabelle diverse di `db` mentre un altro thread chiama ripetutamente `db.close()` — oggi fallisce (RED) con `RuntimeError: dictionary changed size during iteration` o `AttributeError` su `conn is None`.
    2. `test_sqlitedict_uses_wal_normal_sync_and_bounded_cache`: verifica via `PRAGMA journal_mode`, `PRAGMA synchronous` (non `0`/OFF) e inserimento di 500 chiavi che `len(d.cache) <= 256` — oggi fallisce (RED: `delete`, `0`, `500`).
    3. `test_db_auto_recovers_from_corrupted_sqlite_file`: scrive byte casuali in `db.sqlite`, apre `db['viewed']`, verifica quarantena `.corrupt` e operatività trasparente — oggi fallisce (RED: `sqlite3.DatabaseError`).

---

### C2-02 — Trappole UI Modali (`WindowXML`/`WindowXMLDialog`), `busydialognocancel` Non Protetto & Loop `while not isPlaying()` Infiniti
- **Severità**: **P0** | **Assi**: Asse 1 (Trappole UI & Blocco Telecomando)
- **Evidenza Reale**:
  - `specials/globalsearch.py:693-742, 766-777` (`SearchWindow.onClick`, `SearchWindow.Close`): `busy(True)` (`ActivateWindow(busydialognocancel)`) viene chiamato a riga 693 e chiuso a riga 742 **fuori da `try...finally`**. Se `self.CHANNELS.getSelectedItem()` (riga 695) o `self.RESULTS.getSelectedItem()` (riga 697) o `self.EPISODESLIST.getSelectedItem()` (riga 699) è `None`, solleva `AttributeError` lasciando `busydialognocancel` bloccato permanentemente sullo schermo. Analogo rischio in `Close()` (righe 771-776).
  - `platformcode/platformtools.py:2004-2013` (`fakeVideo()`, invocato ad ogni play da Videoteca via `platformcode/launcher.py:450`): `while not is_playing(): if monitor.waitForAbort(0.2): break` è **senza timeout/deadline**. Identico loop infinito in `platformcode/infoplus.py:340-342` (`TrailerWindow.onClick`) e `specials/trailertools.py:341-345` (`Select.onAction`, che inoltre usa `xbmc.sleep(10)` senza `Monitor.abortRequested()`).
  - `platformcode/xbmc_info_window.py:74-82` (`InfoWindow.onAction`), `platformcode/infoplus.py:121-144` (`MainWindow.onAction`), `platformcode/infoplus.py:275-286` (`SearchWindow.onAction`), `platformcode/infoplus.py:349-363` (`TrailerWindow.onAction`): accedono a `self.getControl(...).getSelectedItem().getProperty(...)` **prima** di controllare `action in [BACKSPACE, EXIT]`. Se la lista è vuota o senza selezione, il tasto Indietro solleva `AttributeError` e non raggiunge mai `self.close()`.
  - `platformcode/platformtools.py:132-198` (`Register(xbmcgui.WindowXMLDialog)`): manca completamente `onAction()` (impossibile uscire con Indietro/ESC dal telecomando).
- **Scenario di Fallimento Reale**:
  - Su Android TV Box con solo telecomando D-Pad + tasto Back: (a) cliccare su un risultato durante aggiornamento asincrono in GlobalSearch congela l'interfaccia dietro lo spinner `busydialognocancel` incancellabile; (b) avviare un `.strm` da Videoteca o un trailer YouTube rotto congela il thread plugin in `while not is_playing()` per sempre; (c) premere Back su una finestra `InfoWindow`/`InfoPlus` con lista vuota o `Register` intrappola l'utente nella modale senza via d'uscita.
- **Fix Chirurgico Proposto (`[PONYTAIL-GATE]`)**:
  1. In `specials/globalsearch.py`: proteggere `busy(True)` in `onClick()` e `Close()` con `try...finally: busy(False)` e aggiungere null-check su `getSelectedItem()`.
  2. Aggiungere deadline esplicita (`time.monotonic() + timeout`) + `monitor.waitForAbort(0.1)` in `platformtools.fakeVideo()` (`timeout=5.0`), `infoplus.TrailerWindow.onClick()` (`timeout=10.0`) e `trailertools.Select.onAction()` (`timeout=10.0`, rimuovendo `xbmc.sleep`).
  3. Spostare il controllo `action_id in (BACKSPACE, EXIT)` **in testa** a `onAction()` con null-check su `getSelectedItem()` in `InfoWindow`, `MainWindow`, `SearchWindow`, `TrailerWindow`, e aggiungere `onAction()` a `Register`.
- **Test di Riproduzione (`[SUPERPOWERS-GATE]` — RED → GREEN)**:
  - `tests/unit/test_milestone7_ui_dialog_traps.py`:
    1. `test_globalsearch_onclick_closes_busy_on_none_selected_item`: simula `getSelectedItem() -> None` su `onClick(RESULTS)` e verifica che `Dialog.Close(busydialognocancel)` venga comunque chiamato — oggi fallisce (RED: `AttributeError` e busy resta aperto).
    2. `test_fake_video_and_trailer_wait_exit_on_timeout`: con `isPlaying() -> False` fisso e `abortRequested() -> False`, verifica che `fakeVideo()` e il wait di `TrailerWindow`/`trailertools.Select` ritornino entro il timeout invece di loopare all'infinito — oggi fallisce (RED: loop infinito).
    3. `test_info_dialogs_back_action_closes_even_when_list_empty`: invia `ACTION_NAV_BACK` (92) a `InfoWindow`, `infoplus.MainWindow`, `infoplus.SearchWindow`, `Register` con `getSelectedItem() -> None` e verifica `close()` chiamato senza eccezioni — oggi fallisce (RED: `AttributeError` / nessuna chiusura).

---

### C2-03 — Persistenza Non Atomica, Leak Descrittori `xbmcvfs.File` & I/O Storm su `cookies.dat`
- **Severità**: **P0** | **Assi**: Asse 4 (Persistenza Atomica) + Asse 3 (I/O su Hardware Low-RAM)
- **Evidenza Reale**:
  - `core/filetools.py:260-290` (`write()`): apre `path` direttamente in modalità `"w"` (troncamento immediato in-place prima della scrittura completa). Tutti i file critici passano da qui: `.nfo`/`.json`/`.strm` videoteca (`core/videolibrarytools.py`, `specials/videolibrary.py`, `service.py:255`), `favourites.xml` (`specials/favorites.py:80`), `sources.xml` (`platformcode/xbmc_videolibrary.py:1137,1180`), `<ch>_data.json` (`core/channeltools.py:287,344`), coda download (`specials/downloads.py:446,466,1060`).
  - `core/filetools.py:220-235` (`read()`): nel ramo `xbmc_vfs and vfs`, `f = xbmcvfs.File(path, "r"); data = f.read()` **non chiama mai `f.close()`**, lasciando descrittori aperti fino al GC durante scansioni di 58 canali o videoteca.
  - `core/jsontools.py:121-133, 166-185` (`check_to_backup()`, `update_node()`): `check_to_backup` controlla `if title != "":` sul `bool` restituito da `filetools.write()` (logga sempre errore e non offre recovery); `update_node()` su `load(data) == {}` (file corrotto o race con scrittura non atomica) **non crea backup e sovrascrive l'intero JSON con solo `{node: dict_node}`**, distruggendo tutte le altre chiavi (ricerche salvate, filtri, token, URL).
  - `core/httptools.py:250-271, 635-636` (`load_cookies()`, `save_cookies()`, `downloadpage()`): `save_cookies()` riscrive `cookies.dat` in-place via `cj.save()` **ad ogni singola richiesta HTTP** (anche senza `Set-Cookie`), serializzando gli 8 thread su `cookies_lock` e martellando la flash eMMC; inoltre `cookies_lock` non protegge tra processi (`service.py` vs `default.py`): se un processo legge durante la scrittura in-place dell'altro, `load_cookies()` a riga 260 esegue `os.remove(cookies_file)` cancellando tutti i cookie!
- **Scenario di Fallimento Reale**:
  - Su Android TV Box con flash eMMC lenta: una Ricerca Globale esegue 60–100 riscritture sincrone di `cookies.dat` in pochi secondi causando stall dei worker e perdita sessioni/clearance Cloudflare cross-processo; un OOM-kill o crash durante il salvataggio di `favourites.xml`, `tvshow.nfo`, `search_data.json` o `sources.xml` lascia file a 0 byte e fa azzerare l'intero JSON al successivo `update_node()`.
- **Fix Chirurgico Proposto (`[PONYTAIL-GATE]`)**:
  1. In `core/filetools.py`: chiudere sempre `xbmcvfs.File` in `try...finally` dentro `read()`; in `write()` per path locali (non `smb://` né URL VFS remoti) e modalità di sovrascrittura (`"w"`, `"wb"`), scrivere su `<path>.<pid>.<tid>.tmp`, `flush()`, e rimpiazzare atomicamente con `os.replace(tmp, path)` (cleanup `.tmp` in `except`).
  2. In `core/jsontools.py`: correggere `check_to_backup()` (`if not saved:`), in `get_node_from_file()`/`update_node()` salvare `.bk` se il file esistente non è vuoto ma non parsabile e tentare fallback da `.bk` se valido prima di perdere i nodi preesistenti.
  3. In `core/httptools.py`: rendere `save_cookies()` atomica (`cj.save(tmp)` + `os.replace(tmp, cookies_file)`) e in `downloadpage()` (riga 635) chiamare `save_cookies()` solo quando `bool(req.cookies)` o i cookie della risposta hanno effettivamente aggiornato il jar (eliminando ~90% delle scritture inutili su eMMC).
- **Test di Riproduzione (`[SUPERPOWERS-GATE]` — RED → GREEN)**:
  - `tests/unit/test_milestone8_atomic_persistence.py`:
    1. `test_filetools_read_closes_xbmcvfs_file_and_write_is_atomic`: verifica `close()` chiamato su `xbmcvfs.File` e che un'eccezione a metà scrittura non corrompa/tronchi il file esistente — oggi fallisce (RED: `close()` mai chiamato, file originale troncato).
    2. `test_jsontools_update_node_preserves_backup_on_corrupt_json`: crea un JSON corrotto non vuoto, chiama `update_node()`, verifica creazione `.bk` senza log errore spurio e recovery da `.bk` valido — oggi fallisce (RED: dati persi senza backup).
    3. `test_httptools_skips_cookie_write_when_unchanged_and_saves_atomically`: simula 5 `downloadpage()` senza `Set-Cookie` (0 scritture su disco) + 1 con `Set-Cookie` (scrittura atomica via `os.replace`) — oggi fallisce (RED: scrive 5 volte direttamente in-place).

---

### C2-04 — Pipeline Playback/Resolver Fragile: Leak `DialogProgress`, AutoPlay Rotto & Tracking Visione Instabile
- **Severità**: **P0** | **Assi**: Asse 5 (Pipeline Playback, Resolver & Error Recovery)
- **Evidenza Reale**:
  - `core/servertools.py:266-395` (`resolve_video_urls_for_playing`): `progreso` (`DialogProgress` modale) non è protetto da `try...finally`. Eccezioni a riga 284 (`int(None)` se `resolve_priority` mancante), riga 335 (`__import__('servers.debriders.%s')` fuori `try...except`), o `test_video_exists()` con ritorno non booleano (riga 318) lasciano il dialogo aperto bloccando la GUI. Inoltre, se l'import di `server_module` fallisce (riga 298), `video_exists` rimane `True` e riga 326 entra comunque nel loop tentando `None.get_video_url()`; `progreso.iscanceled()` non viene mai verificato tra un tentativo e il successivo.
  - `core/autoplay.py:70-139` (`start()`):
    - Righe 71 e 99: `play_item = Item` (assegna la **classe** `Item`, non un'istanza) e poi `play_item.autoplay = True` → **muta l'attributo di classe `Item.autoplay = True` per tutti gli `Item` futuri**!
    - Righe 113-117: `# sleep(3)` commentato → `platformtools.is_playing()` è valutato a **0ms** dopo `xbmc_player.play()`, quando Kodi non ha ancora aperto lo stream HLS/HTTP → AutoPlay crede che il link abbia fallito, passa subito al mirror successivo e interrompe il video funzionante!
  - `platformcode/platformtools.py:1248-1272, 1305-1333, 1630-1674` (`play_video`, `get_video_seleccionado`):
    - Righe 1249, 1271-1272: `headers = httptools.default_headers; headers['Referer'] = ...` muta il dizionario globale `httptools.default_headers` in-place contaminando il `Referer` di tutte le richieste HTTP successive.
    - Righe 1306, 1322: su fallimento `install_inputstream()` in modalità `strm=True`, ritorna `None` senza chiamare `xbmcplugin.setResolvedUrl(..., False, ...)`.
    - Riga 1654: `if 'mpd' in video_urls[seleccion][0]:` accede a `video_urls[seleccion]` fuori dal guard `if seleccion < len(video_urls):` (riga 1639) → `IndexError` su `seleccion >= len(video_urls)`.
  - `platformcode/xbmc_videolibrary.py:23-122, 1278-1313` (`mark_auto_as_watched`, `NextDialog`): thread di monitoraggio **non-daemon** (riga 120), crash se `watched_setting`/`next_ep` sono `None` (righe 41, 44), uso del globale mutabile `INFO` (riga 1278-1279) letto da `NextDialog.__init__` senza `try...finally` su `file_open`, e riapertura `platformtools.serverWindow()` da background thread (riga 105) + `db.close()` globale (riga 112) anche quando il player non è mai partito (`total_time == 0`).
- **Scenario di Fallimento Reale**:
  - Premendo Play su un link: un debrider/server rotto lascia `DialogProgress` bloccato sulla UI; con AutoPlay attivo, un video HLS valido viene interrotto dopo pochi millisecondi perché `is_playing()` è ancora `False`, facendo ciclare tutti i mirror fino al falso errore finale; un `Referer` di un video host contamina tutte le chiamate scraping successive; su errore playback, il thread `mark_auto_as_watched` non-daemon può crashare o riaprire una finestra modale dal thread sbagliato.
- **Fix Chirurgico Proposto (`[PONYTAIL-GATE]`)**:
  1. `core/servertools.py`: usare `platformtools.progress_dialog(...)` (o `try...finally: progreso.close()`), impostare `video_exists = False` su `server_module is None`, wrappare `__import__('servers.debriders...')` in `try...except`, fallback `int(config.get_setting("resolve_priority") or 0)`, e interrompere il loop se `progreso.iscanceled()`.
  2. `core/autoplay.py`: rimuovere `play_item = Item` / `play_item.autoplay = True` (impostare `autoplay=True` solo sull'istanza clonata/passata) e attendere fino a `5.0s` con `xbmc.Monitor().waitForAbort(0.25)` uscendo subito appena `platformtools.is_playing()` è `True`.
  3. `platformcode/platformtools.py`: usare `headers = httptools.default_headers.copy()` (senza mutare `httptools.default_headers`), spostare i check `mpd`/`hls` dentro `if 0 <= seleccion < len(video_urls):`, e su fallimento `install_inputstream()` con `strm=True` chiamare `setResolvedUrl(..., False, ...)`.
  4. `platformcode/xbmc_videolibrary.py`: avviare `mark_as_watched_subThread` con `daemon=True`, safe-cast su `watched_setting`/`next_ep`, passare `info_path` come kwarg a `NextDialog` (chiudendo `f` in `try...finally`) invece del globale `INFO`, e aprire `serverWindow` solo se `itemlist` non è vuoto e `not monitor.abortRequested()`.
- **Test di Riproduzione (`[SUPERPOWERS-GATE]` — RED → GREEN)**:
  - `tests/unit/test_milestone9_playback_resolver.py`:
    1. `test_resolve_video_urls_closes_progress_on_import_error_and_cancel`: verifica chiusura `DialogProgress` su `resolve_priority=None`, su server/debrider non importabile (`video_exists=False`), e interruzione su `iscanceled() == True` — oggi fallisce (RED: `TypeError` / dialog leak / `AttributeError`).
    2. `test_autoplay_does_not_mutate_item_class_and_waits_for_player_start`: verifica che `Item.autoplay` non venga impostato sulla classe e che `autoplay.start()` riconosca un player che diventa `isPlaying() == True` dopo 0.5s senza saltare al 2° mirror — oggi fallisce (RED: `Item.autoplay is True` e salta al 2° server).
    3. `test_play_video_does_not_mutate_default_headers_and_handles_oob_selection`: verifica `httptools.default_headers` immutato dopo `play_video()` e nessun `IndexError` su `get_video_seleccionado()` con `seleccion >= len(video_urls)` — oggi fallisce (RED: `default_headers['Referer']` mutato + `IndexError`).

---

### C2-05 — Stato Globale Concorrente Corrotto (`resolverdns` TTL/Send, `tmdb.otmdb_global`, `servertools` Timeout Race) & Thread Pool Senza Cap
- **Severità**: **P1** | **Assi**: Asse 2 (Stato Globale & Race Condition) + Asse 3 (Performance Low-RAM)
- **Evidenza Reale**:
  - `core/resolverdns.py:103, 141-142, 182, 257-275`:
    - Riga 103: `current_date = datetime.datetime.now()` è fissato a import-time; in `service.py` (processo persistente su Android TV Box always-on) `current_date - cache.get('datetime')` non supera mai 1 ora → la cache DoH non scade mai!
    - Righe 257-273 (`CipherSuiteAdapter.send`): su `(HTTPError, ConnectionError, SSLError)` al secondo tentativo (`flushedDns=True`) ingoia l'eccezione e **ritorna `None`** invece di fare `raise`, provocando `AttributeError: 'NoneType' object has no attribute 'elapsed'` in `requests.Session.send()` e oscurando l'errore reale.
  - `core/tmdb.py:65, 223, 245, 251-283`: `_EXECUTOR = ThreadPoolExecutor(max_workers=_TMDB_THREADS)` (fino a 10+ thread senza cap) esegue `set_infoLabels_item()` in parallelo mutando il globale di modulo `otmdb_global` senza alcun lock → race condition che mescola metadati di serie/episodi diversi.
  - `core/servertools.py:752, 790-807` (`check_list_links`, `check_video_link`): `ThreadPoolExecutor()` **senza `max_workers`** (fino a 32 thread) e ogni thread fa `ant_timeout = httptools.HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT; httptools.HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT = timeout ... finally: restore` → race condition che corrompe permanentemente il timeout HTTP globale!
  - Ulteriori 6 `ThreadPoolExecutor()` senza `max_workers` cap: `core/support.py:120, 1351, 1528` e `specials/videolibrary.py:56, 75, 428` (violazione ADR-002 su hardware low-RAM).
  - `core/item.py:351`: `Item.tourl()` usa `jsontools.dump()` con `indent=4, sort_keys=True`, aggiungendo whitespace superfluo ad ogni URL Kodi (amplificato dalla doppia codifica di `downloadItemlist` in `core/support.py:1131` e `specials/search.py:307`, >78 KB per 50 item). Inoltre `core/support.py:1645-1647` contiene regex VTT `(?:[ \-\w]+:[\w\%\d:]+)*\n` soggetta a backtracking esponenziale (verificato: 110ms già a `n=14` ripetizioni `a:a:`).
- **Scenario di Fallimento Reale**:
  - Su Android TV Box lasciato acceso 24/7: i siti streaming che cambiano IP CDN smettono di rispondere finché Kodi non viene riavviato perché il TTL DoH non scade mai; gli errori SSL/connessione producono traceback fuorvianti su `NoneType`; la navigazione di cataloghi/stagioni mescola trame/poster TMDB e spawna 16–32 thread simultanei causando picchi di RAM/GC e timeout globali bloccati a 3s dopo `check_list_links`.
- **Fix Chirurgico Proposto (`[PONYTAIL-GATE]`)**:
  1. `core/resolverdns.py`: sostituire `current_date` globale con `datetime.datetime.now()` in `_resolve()` e `write_to_cache()`; in `CipherSuiteAdapter.send()`, fare `raise` quando `flushedDns=True` (o se `not parse.netloc`).
  2. `core/tmdb.py`: convertire `otmdb_global` in `threading.local()` (o cache per-thread) e applicare cap `min(8, max(1, _TMDB_THREADS))`.
  3. `core/servertools.py` & `core/httptools.py`: sostituire la mutazione globale di `HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT` in `check_video_link()` con override `threading.local()` in `httptools` (o passando timeout esplicito) e impostare `max_workers=min(8, ...)` su tutti i 7 `ThreadPoolExecutor()` residui (`servertools.py:752`, `support.py:120,1351,1528`, `videolibrary.py:56,75,428`).
  4. `core/item.py:351`: serializzare `tourl()` in JSON compatto (`separators=(',', ':')`, backward-compatible con `fromurl()`); `core/support.py:1645-1647`: sostituire la regex VTT backtracking con pattern lineare `[^\n]*\n`.
- **Test di Riproduzione (`[SUPERPOWERS-GATE]` — RED → GREEN)**:
  - `tests/unit/test_milestone10_concurrency_perf.py`:
    1. `test_resolverdns_ttl_uses_current_time_and_reraises_after_flush`: avanza il clock >1h dopo l'import e verifica cache miss DoH; simula 2 `ConnectionError` consecutivi in `CipherSuiteAdapter.send()` e verifica `raise ConnectionError` (non `None`) — oggi fallisce (RED: cache non scade e `send()` ritorna `None`).
    2. `test_check_video_link_concurrent_does_not_corrupt_global_timeout`: esegue `check_video_link` da 4 thread concorrenti e verifica che `HTTPTOOLS_DEFAULT_DOWNLOAD_TIMEOUT` resti intatto — oggi fallisce (RED: timeout globale corrotto).
    3. `test_item_tourl_compact_roundtrip_and_vtt_regex_linear`: verifica `Item.tourl()` senza `\n`/spazi di indentazione + roundtrip `fromurl()`, e che `support.py` VTT cue regex completi su `n=30` ripetizioni `a:a:` in `< 50ms` — oggi fallisce (RED: JSON indentato e ReDoS >10s).

---

## Osservazioni Secondarie Tracciate (Fuori Top-5)

Elementi reali emersi dalla scansione ma a priorità inferiore rispetto alla Top-5 (da valutare in un ciclo successivo):
1. **`addon.xml:11-13` (`reuselanguageinvoker`)**: `<reuselanguageinvoker>true</reuselanguageinvoker>` non è attivo (scelta conservativa corretta finché non si completa C2-01/C2-05 sui globali di modulo).
2. **`servers/torrent.py:98-142` (`elementum_monitor`, schedulato ogni 1s in `service.py:474`)**: usa `xbmc.translatePath` (deprecato Kodi 20+), `open(monitor, "r").read()` senza `with` (FD leak ogni secondo se Elementum è installato) e `requests.get(elementum_host + 'pause/' + name)` senza `timeout` a riga 137.
3. **`channelselector.py:148-155` & `core/channeltools.py:237-291`**: in `tiny_mode`, `filterchannels()` riapre e ri-parsa ogni `channels/<ch>.json` una seconda volta dentro il loop; `get_channel_setting()` rilegge `<ch>_data.json` da disco ad ogni singola invocazione senza cache a breve TTL.
4. **`core/support.py:1131,1157,1174` & `specials/search.py:307`**: doppia serializzazione `Item.tourl()` dentro `downloadItemlist` e `itemlist` raggruppato (mitigata parzialmente da C2-05 JSON compatto, eliminabile passando un riferimento temporaneo su disco/cache in futuro).
5. **`specials/globalsearch.py:24-26,89-90`**: `moduleDict`, `searchActions`, `thread` condivisi a livello modulo tra finestre annidate `Search(item, self.thActions)` (`globalsearch.py:678,688`).
