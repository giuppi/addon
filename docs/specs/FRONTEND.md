# FRONTEND.md — Standard UX Kodi (`platformcode/`, `channelselector.py`, `contextmenu.py`)

## 1. Principi `[IMPECCABLE-GATE]`
1. **Zero Freeze Main Thread**: nessuna I/O di rete o parsing pesante sul thread UI senza feedback di progresso cancellabile e timeout garantito.
2. **Ciclo di Vita Dialoghi**: ogni `dialog_progress()` / `dialog_progress_bg()` deve usare un context manager o `try...finally: dialog.close()`.
3. **Cancellazione Reattiva**: nei loop con `DialogProgress`, controllare `progress.iscanceled()` a ogni iterazione e interrompere immediatamente eventuali worker/future pendenti.
4. **Messaggi Azionabili**: errori brevi in italiano/localizzati (`strings.po`), senza traceback grezzi mostrati all'utente; dettagli tecnici solo su `logger.error()`.

## 2. Interventi Prioritari in `platformcode/`
- **`platformcode/platformtools.py`**:
  - **Context manager `progress_dialog`**: introdurre helper `progress_dialog(heading, message="", background=False)` per garantire `.close()` anche in presenza di eccezioni o `return` anticipati.
  - **`handle_wait` (`platformtools.py:1289-1313`)**: `espera = dialog_progress(...)` non viene mai chiuso (`close()`) né usa `try...finally`; inoltre `old_div(100, time_to_wait)` per `time_to_wait <= 0` causa `ZeroDivisionError`.
  - **`set_infolabels` (`platformtools.py:600-628`)**: supportare `listitem.getVideoInfoTag()` su Kodi >= 20 (`config.get_platform(True)['num_version'] >= 20`) mantenendo fallback `listitem.setInfo("video", ...)` per Kodi 19 Matrix.
  - **`render_items` (`platformtools.py:400-405`)**: sostituire `ThreadPoolExecutor()` senza cap con `max_workers` limitato o esecuzione diretta per liste piccole (creare thread per 20-30 `ListItem` CPU-bound è controproducente sotto GIL).
  - **`set_view_mode` (`platformtools.py:580-597`)**: usa SQL string interpolation (`format(...)`) invece di query parametrizzate SQLite (`?`) e apre/chiude connessione ad ogni navigazione con bare `except: pass`.
  - **`resume_playback` (`platformtools.py:1675-1681`)**: `Dialog.show()` con polling loop `xbmc.sleep(100)` x 100 senza `try...finally: Dialog.close()`.
- **`platformcode/launcher.py`**:
  - `findvideos` (`launcher.py:348-368`): `p_dialog` chiuso fuori da `try...finally` (anche se `except` cattura `Exception`, un `BaseException` o refactor futuro lo lascerebbe aperto).
  - Gestione errori (`launcher.py:208-235`): mantenere la distinzione `WebErrorException` vs `ChannelScraperException`, aggiungendo codici errore chiari.
- **`platformcode/xbmc_videolibrary.py`**:
  - `mark_auto_as_watched` (`xbmc_videolibrary.py:23-113`): istanzia un nuovo `xbmc.Monitor()` a ogni iterazione del `while` (`while not xbmc.Monitor().abortRequested():`, riga 51) e usa `time.sleep(1)` (riga 31) invece di `monitor.waitForAbort(1)`. Istanziare un solo `monitor = xbmc.Monitor()` fuori dal loop.

## 3. `channelselector.py` & `Tiny Mode`
- `filterchannels` (`channelselector.py:148-155`): in `tiny_mode`, riapre e riparsa ogni file JSON con `open(channel_path)` senza `encoding='utf-8'` nonostante `channeltools.get_channel_parameters(channel)` abbia già caricato il JSON alla riga 129! Riutilizzare i metadati già letti da `channeltools` (zero I/O duplicato).
- `channelselector.py:192-195`: sostituire bare `except:` con `except Exception:`.

## 4. `contextmenu.py` & `platformcode/contextmenu/`
- `contextmenu.py:20-21`: apre due file descriptor (`f = open(LOCAL_FILE)` e poi `open(LOCAL_FILE).read()`, lasciando il secondo non chiuso esplicitamente). Usare `with open(LOCAL_FILE, encoding="utf-8") as f:`.
- `platformcode/contextmenu/tvshow_options.py:50-54,82-104`: `execute_sql` usa string interpolation SQL (`LIKE "%s" % Id`) e bare `except:`. Convertire a query parametrizzate e `with sqlite3.connect(...)`.
