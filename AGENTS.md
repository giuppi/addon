# AGENTS.md — Stream4Me (`plugin.video.s4me`) Governance Router

Kodi Python 3 video addon (fork italiano di Alfa/KoD, GPL-3.0). Target runtime: Kodi 19–22 (Python 3.8–3.12+).

## Behavioral Gates (Mandatory Every Turn)
1. **`[PONYTAIL-GATE]`**: Nessuna riscrittura da zero, nessuna dipendenza pesante incompatibile con Kodi. Usa stdlib Python 3 e API ufficiali Kodi (`xbmcvfs`, `xbmc.Monitor`, `concurrent.futures`, `requests`/`urllib`). Aggiorna `docs/specs/STATE.md` a inizio e fine attività.
2. **`[SUPERPOWERS-GATE]`**: Spec-First & TDD. Nessuna modifica a `core/`, `platformcode/`, `channels/`, `servers/`, `specials/`, `service.py`, `default.py` senza: (a) contratto congelato in `docs/specs/CONTRACTS.md`, (b) micro-piano approvato (max 5 punti), (c) test in `tests/` (Red → Green → Refactor).
3. **`[CAVEMAN-GATE]`**: Alta densità di segnale. Zero convenevoli. Cita sempre percorsi reali e numeri di riga.
4. **`[IMPECCABLE-GATE]`**: Zero freeze del main thread Kodi, `DialogProgress`/`DialogProgressBG` sempre cancellabili (ove applicabile) e chiusi in `try...finally`, messaggi brevi e azionabili.
5. **`[SECURITY-AUDIT-GATE]`**: Confina/rimuovi `eval()`, `exec()`, `js2py`, sanitizza percorsi download, verifica SSL/TLS e previeni leak di cookie/token nei log.

## Verification Commands
```bash
# Headless unit tests (con stub moduli Kodi — target Milestone 1)
pytest tests/unit -q

# Linting statico (target Milestone 1)
ruff check core/ platformcode/ specials/ service.py default.py channelselector.py contextmenu.py

# Legacy live channel suite (richiede rete + sakee + HtmlTestRunner + parameterized)
./tests/run.sh [channel_name]
```

## Scoped Specs Routing Table
| Documento | Ambito |
| :--- | :--- |
| [STATE.md](docs/specs/STATE.md) | Stato corrente, top-5 azioni urgenti, prossimo task (Milestone 1) |
| [BLUEPRINT.md](docs/specs/BLUEPRINT.md) | Perimetro, inventario funzionalità core, obiettivi di stabilità, non-goal |
| [ARCHITECTURE.md](docs/specs/ARCHITECTURE.md) | Topologia addon, diagramma flussi Mermaid, cause-freeze rilevate, ADR |
| [CONTRACTS.md](docs/specs/CONTRACTS.md) | Contratti minimi congelati (`Item`, `httptools`, `channels/`, `servers/`, timeout/CB) |
| [BACKEND.md](docs/specs/BACKEND.md) | Piano tecnico `core/`, `service.py`, `channels/`, `servers/`, `lib/`, `specials/` |
| [FRONTEND.md](docs/specs/FRONTEND.md) | Standard UX Kodi per `platformcode/`, `channelselector.py`, `contextmenu.py` |
| [SECURITY.md](docs/specs/SECURITY.md) | Audit `js2py`/`eval`/`exec`, SSL/TLS, sanitizzazione download, privacy log |
| [TESTING.md](docs/specs/TESTING.md) | Strategia `pytest` headless con stub Kodi e linting `ruff` |
| [CODE_STYLE.md](docs/specs/CODE_STYLE.md) | Convenzioni Python 3.8–3.12+, divieto bare `except:`, limiti complessità |
