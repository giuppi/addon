# SECURITY.md — Audit Sicurezza, Hardening e Privacy Log

Stato audit `[SECURITY-AUDIT-GATE]` aggiornato al **2026-11-28** (Milestone 4 completata).

## 1. Esecuzione Dinamica Codice (`eval`, `exec`, `js2py`)

| File:Riga | Costrutto Originale | Stato | Mitigazione Applicata |
| :--- | :--- | :--- | :--- |
| `core/downloader.py:356-364` | `eval(data)` | **MITIGATO** | Sostituito con `json.loads()` + fallback `ast.literal_eval()` + check `isinstance(..., dict)` |
| `specials/tvmoviedb.py:2836-2854` | `eval(data_items)` | **MITIGATO** | Sostituito con `_parse_mal_items()` (`html.unescape` + `json.loads` + fallback `ast.literal_eval` + check `list`) |
| `core/scraper.py:52-56` | `exec("import core." + ...)` | **MITIGATO** | Sostituito con `scrapertools.safe_import("core", ...)` (`^[A-Za-z0-9_]+$` + `importlib.import_module`) |
| `core/videolibrarytools.py:1050-1051` | `exec("import channels." + ...)` | **MITIGATO** | Sostituito con `scrapertools.safe_import("channels", ...)` |
| `specials/news.py:360-364` | `exec("import channels." + ...)` | **MITIGATO** | Sostituito con `scrapertools.safe_import("channels", ...)` |
| `specials/videolibrary.py:433-436` | `exec("import channels." + ...)` | **MITIGATO** | Sostituito con `scrapertools.safe_import(pkg, ...)` |
| `servers/userload.py:9-31,51-57` | `eval(...)` + `globals()[...]` | **MITIGATO** | Sostituito con evaluator AST ristretto `_safe_eval_str_expr()` su env locale |
| `servers/zippyshare.py:10-43,77` | `eval(numbers)` | **MITIGATO** | Sostituito con evaluator AST aritmetico ristretto `_safe_eval_arith()` |
| `core/js_runtime.py:82,85` | `js2py.eval_js(...)` | **CONFINATO** | `disable_pyimport()`, daemon thread con timeout (`5.0s`), `E_JS_UNSUPPORTED` su Python >= 3.12 |

Verifica statica post-hardening: **0 chiamate** `eval()`/`exec()` in `core/`, `platformcode/`, `specials/`, `servers/`, `channels/`, `service.py`, `default.py`, `channelselector.py`, `contextmenu.py`.

## 2. Path Traversal & Sanitizzazione File Download
- **`core/filetools.py:60-109`**: introdotti `sanitize_filename()` (rimuove `/\:*?"<>|`, caratteri di controllo, sequenze `..`, nomi riservati Windows) e `safe_join()` (verifica `os.path.commonpath` e blocca traversal con `ValueError('E_PATH_INVALID: ...')`).
- **`core/filetools.py:112-139`**: `validate_path()` aggiornato per rimuovere segmenti `..`.
- **`core/downloadtools.py:74-80`**: risolto bug `return s` nel loop di `limpia_nombre_caracteres_especiales()`.
- **`specials/downloads.py:33-35,195-199,247-250,330-358,388,602,678,1049`**: introdotto `_safe_download_path()` basato su `filetools.safe_join(DOWNLOAD_PATH, ...)` per tutte le operazioni su `downloadFilename` e `write_json()`.

## 3. SSL/TLS & Configurazioni Rete
- **`core/httptools.py`**: rimossa la soppressione globale `urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)`; `session.verify = opt.get('verify', True)` mantiene `verify=True` come default inviolabile.
- **Debito residuo tracciato (`verify=False` esplicito in moduli legacy)**:
  - `channels/mediasetplay.py:37` (chiamata HTTP a import-time con `verify=False`)
  - `servers/doodstream.py:23,40`, `servers/gounlimited.py:16`, `servers/wstream.py:24,27,33,36,46,69,110`
  - `lib/unshortenit.py:571` (libreria vendored), `tests/test_generic.py:383,385` (test live legacy)
- **Debito residuo tracciato (token proxy statici)**:
  - `core/httptools.py:39-41`: `cf_proxy_list` mantiene gli endpoint/token Cloudflare Worker preesistenti (nessun nuovo segreto introdotto nel repo).

## 4. Privacy dei Log Kodi (`kodi.log`) & Export Pastebin
- **`core/httptools.py:671-709`**: `fill_fields_post()` redige con `"[REDACTED]"` i cookie (`Cookies`) e gli header sensibili (`Authorization`, `Proxy-Authorization`, `Cookie`, `Set-Cookie`, `Px-Token`, `X-Api-Key`) sia in richiesta che in risposta.
- **`platformcode/logger.py:9-27`**: introdotto `sanitize_log_text(text)` per mascherare header sensibili, token `Bearer` e parametri query/KV (`api_key`, `apikey`, `token`, `access_token`, `password`, `passwd`, `secret`).
- **`specials/setting.py:961`**: `log_data = logger.sanitize_log_text(filetools.read(log_path))` applica lo scrubbing prima dell'upload di `kodi.log` verso i servizi pastebin.

## 5. SQL Injection Locale (`sqlite3`)
- **`platformcode/platformtools.py:577`** e **`platformcode/contextmenu/tvshow_options.py:91`**: convertiti a query parametrizzate (`cursor.execute(sql, params)`).
- **`service.py:531`**: query statica `'select * from viewed'` senza input utente.
- **Debito residuo tracciato**: `platformcode/xbmc_videolibrary.py:1048` (`execute_sql_kodi(sql)` esegue stringhe SQL interne passate dai caller di videolibrary).
