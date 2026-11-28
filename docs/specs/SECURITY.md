# SECURITY.md — Audit Sicurezza, Hardening e Privacy Log

## 1. Superficie di Rischio Identificata (Evidenze Reali)

### 1.1 Esecuzione Dinamica Codice (`eval`, `exec`, `js2py`)
| File:Riga | Costrutto | Rischio | Piano di Mitigazione |
| :--- | :--- | :--- | :--- |
| `core/downloader.py:355` | `self._download_info = eval(data)` | Code execution se file stato `.download` corrotto/manomesso | Sostituire con `json.loads` / `ast.literal_eval` (retrocompatibile con dict legacy) |
| `specials/tvmoviedb.py:2840` | `data_items = eval(data_items)` | RCE potenziale su dati serializzati | Sostituire con `json.loads` / `ast.literal_eval` |
| `core/scraper.py:55`, `core/videolibrarytools.py:1055`, `specials/news.py:365`, `specials/videolibrary.py:440` | `exec("import channels." + ...)` | Injection se nome canale non validato | Sostituire con `importlib.import_module()` + whitelist `[a-zA-Z0-9_]+` |
| `servers/userload.py:31`, `servers/zippyshare.py:41` | `eval` / `exec` su payload remoto | RCE da risposta HTML remota non fidata | Deprecare/rimuovere o sostituire con parser statico AST/regex |
| `lib/js2py` + `servers/doodstream.py:4,144`, `servers/streamtape.py`, `servers/mystream.py` | `js2py.eval_js(...)` (`pyimport` abilitato di default!) | RCE sandbox escape su JS remoto + rotto su Python 3.12+ | Disabilitare `pyimport` se usato in Python <= 3.11; isolare/sostituire con parsing Python puro |

### 1.2 Path Traversal & Sanitizzazione File Download
- **`core/downloadtools.py:74-90`**: bug critico di indentazione (`return s` dentro il `for` loop alla riga 80). `limpia_nombre_caracteres_especiales()` rimuove **solo** `\` e lascia intatti `/`, `:`, `*`, `?`, `"`, `<`, `>`, `|`!
- **`core/filetools.py:53-75`**: `validate_path()` rimuove solo `:*?<>|`, consentendo `/` e `..` nei nomi file.
- **`specials/downloads.py:1032,1115,1139,1171-1172`**: `naming` in `write_json()` (`specials/downloads.py:1025-1032`) concatena `title`/`fulltitle` remoti direttamente in `filetools.join(DOWNLOAD_LIST_PATH, naming + ".json")` senza sanitizzare separatori di percorso o `..`. Un titolo malevolo con `../../` può scrivere fuori da `DOWNLOAD_LIST_PATH` o `DOWNLOAD_PATH`.
- **Requisito**: introdurre `sanitize_filename(name)` in `core/filetools.py` (rimuove `/\:*?"<>|` e sequenze `..`, normalizza whitespace, verifica `os.path.commonpath` entro la root di download/lista).

### 1.3 SSL/TLS & Dipendenze Rete
- **`core/httptools.py:22`**: `urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)` sopprime globalmente ogni avviso TLS.
- **`servers/` (9 occorrenze)** & **`channels/mediasetplay.py:37`** & **`lib/unshortenit.py:571`** & **`tests/test_generic.py:383,385`**: passano `verify=False` disabilitando la validazione dei certificati.
- **`core/httptools.py:39-41`**: `cf_proxy_list` contiene endpoint `workers.dev` e `token` statici hardcoded nel sorgente.
- **Requisito**: mantenere `verify=True` come default inviolabile in `core/`; eventuali override `verify=False` nei singoli server vanno segnalati e mai promossi a default; nessuna credenziale o token API nuovo hardcoded nel repo.

### 1.4 Privacy dei Log Kodi (`kodi.log`)
- **`core/httptools.py:464-465,493,507-508`**: `show_infobox()` stampa su `logger.debug()` (quando `alfa_s=False`, default!) l'intero cookie jar (`req.cookies`) e tutti i `req_headers` (inclusi `Cookie`, `Authorization`, `Px-Token`).
- **`specials/setting.py:1049-1097`**: funzione di upload log su pastebin pubblici (`report_menu`). Se il debug è attivo (`settings.xml` ha `debug` attivabile da UI), cookie di sessione/debrider o token TVDB rischiano di finire su pastebin pubblici!
- **Requisito**: redigere (`[REDACTED]`) header sensibili (`Authorization`, `Cookie`, `Set-Cookie`, `Px-Token`, `X-Api-Key`) e valori cookie in `fill_fields_post()` / `show_infobox()` e mascherare credenziali/token nei logger helper.

### 1.5 SQL Injection Locale (`sqlite3`)
- **`platformcode/platformtools.py:584-594`** e **`platformcode/contextmenu/tvshow_options.py:50-54`** e **`service.py:500-521`**: query SQL costruite via concatenazione/`.format()`. Convertire a query parametrizzate (`cursor.execute(sql, params)`) quando si toccano quei moduli.
