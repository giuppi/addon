# GEMINI.md — Stream4Me (`plugin.video.s4me`) Context Router

Workspace router per Gemini/Antigravity. Kodi Python 3 addon (GPL-3.0). Target: Kodi 19–22 (Python 3.8–3.12+).

## Regole Invarianti (5 Behavioral Gates)
- **`[PONYTAIL-GATE]`**: Fix minimi e radicati sulla root cause, stdlib Python 3 + API ufficiali Kodi (`xbmcvfs`, `xbmc.Monitor`, `concurrent.futures`, `requests`/`urllib`). Nessuna nuova dipendenza incompatibile con Kodi. Aggiorna sempre `docs/specs/STATE.md` a inizio e fine task.
- **`[SUPERPOWERS-GATE]`**: Spec-First & TDD obbligatori prima di toccare codice applicativo (`core/`, `platformcode/`, `channels/`, `servers/`, `specials/`, `service.py`, `default.py`): contratto in `docs/specs/CONTRACTS.md` + micro-piano ≤ 5 punti + test in `tests/` (Red → Green → Refactor).
- **`[CAVEMAN-GATE]`**: Report tecnici compatti basati solo su file e righe realmente letti.
- **`[IMPECCABLE-GATE]`**: Zero freeze sul main thread Kodi; tutti i `DialogProgress`/`DialogProgressBG` chiusi in `try...finally`.
- **`[SECURITY-AUDIT-GATE]`**: Niente `eval()`/`exec()`/`js2py` non confinati, sanitizzazione path download, niente disabilitazione SSL silente, niente cookie/token in chiaro nei log.

## Comandi di Verifica
```bash
pytest tests/unit -q
ruff check core/ platformcode/ specials/ service.py default.py channelselector.py contextmenu.py
python -m py_compile default.py service.py channelselector.py contextmenu.py
```

## Mappa Documentazione (`docs/specs/`)
- `docs/specs/STATE.md`: stato sessione, 5 priorità validate, Milestone 1.
- `docs/specs/BLUEPRINT.md`: perimetro funzionale, inventario, non-goal.
- `docs/specs/ARCHITECTURE.md`: topologia, flusso Mermaid, colli di bottiglia reali, ADR.
- `docs/specs/CONTRACTS.md`: contratti congelati (`Item`, `httptools`, `channels/`, `servers/`, error/timeout/CB).
- `docs/specs/BACKEND.md`: risanamento `core/`, `service.py`, `specials/`, `channels/`, `servers/`, `lib/`.
- `docs/specs/FRONTEND.md`: UX Kodi, `platformcode/`, `channelselector.py`, `contextmenu.py`.
- `docs/specs/SECURITY.md`: audit `js2py`/`eval`, TLS, download path traversal, log scrubbing.
- `docs/specs/TESTING.md`: test suite headless `pytest` + stub `xbmc*` + `ruff`.
- `docs/specs/CODE_STYLE.md`: standard Python 3.8–3.12+, divieto bare `except:`, limiti complessità.
