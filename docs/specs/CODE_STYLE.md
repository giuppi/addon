# CODE_STYLE.md — Convenzioni Python & Kodi (3.8–3.12+)

## 1. Compatibilità Versioni
- **Target**: Python 3.8 – 3.12+ (Kodi 19 Matrix → Kodi 22 Piers).
- Nei file nuovi o modificati:
  - Non aggiungere nuovi shim Python 2 (`from __future__ import division`, `from builtins import ...`, `from past.utils import old_div`, `PY3 = ...`, `unicode = str`).
  - Rimuovere shim Python 2 nei blocchi toccati se sicuro e coperto da test.
  - Usare `encoding="utf-8"` esplicito in tutte le `open(...)` testuali e `with open(...) as f:`.

## 2. Gestione Errori (Divieto di Bare `except:`)
- **Vietato** scrivere `except:` senza classe di eccezione nei file nuovi o modificati (rilevate oggi **284** occorrenze nei moduli core/platform/specials/root, **93** in `channels/`, **42** in `servers/`).
- Usare sempre `except Exception as exc:` (o eccezioni specifiche `OSError`, `ValueError`, `requests.RequestException`, `json.JSONDecodeError`).
- Non inghiottire silenziosamente eccezioni di sicurezza, I/O critico o parsing: loggare con `logger.error()` o propagare in modo controllato.

## 3. Risorse, Lock & Concorrenza
- File, socket, connessioni SQLite e lock (`threading.Lock`) devono usare `with` (`try...finally` per dialoghi Kodi).
- Ogni chiamata HTTP (`requests`, `urllib.request`, `http.client`) deve specificare `timeout` numerico o tupla `(connect, read)`.
- Ogni `ThreadPoolExecutor` deve specificare `max_workers` esplicito e limitato (non `None`).
- Nei loop di background (`service.py`, monitor playback), usare `monitor.waitForAbort(seconds)` invece di `time.sleep()` o `xbmc.sleep()` lunghi.

## 4. Complessità & Pulizia (`[PONYTAIL-GATE]`)
- Funzioni piccole, nesting max 3–4 livelli, early return.
- Niente codice duplicato tra moduli: centralizzare in `core/` o `platformcode/`.
- Preservare le firme pubbliche di `channels/`, `servers/` e `core/item.py`.
- Usare `importlib.import_module()` al posto di `exec("import ...")` o `__import__` con stringhe non validate.

## 5. Configurazione Linting Target (`ruff`)
- Regole minime iniziali: `E9`, `F` (Pyflakes: variabili non definite/unused), `E722` (bare except), `B` (flake8-bugbear su file toccati).
- Line length consigliata: `120` caratteri (per compatibilità con il codice esistente).
