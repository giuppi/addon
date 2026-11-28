# 00-core-governance.md — Regole di Esecuzione Autonoma Controllata

Queste regole governano ogni intervento sul repository `Stream4me/addon` (`plugin.video.s4me`).

## 1. Workflow Obbligatorio per Ogni Modifica
1. **Read State**: leggi `docs/specs/STATE.md` e verifica la milestone attiva.
2. **Spec Check**: verifica che i contratti interessati siano congelati in `docs/specs/CONTRACTS.md`. Se un contratto manca o cambia, aggiornalo prima di scrivere codice.
3. **Micro-Plan**: formula un micro-piano di massimo 5 punti e ottieni approvazione quando si apre una nuova Milestone o modifica ad alto impatto.
4. **TDD (Red → Green → Refactor)**:
   - Scrivi prima il test headless in `tests/` (usando stub Kodi per `xbmc`, `xbmcgui`, `xbmcplugin`, `xbmcaddon`, `xbmcvfs`).
   - Verifica il fallimento atteso (Red).
   - Applica la patch minima sulla root cause (Green).
   - Verifica `pytest` + `ruff` e rimuovi eventuale codice morto/duplicato (Refactor).
5. **State Sync**: aggiorna `docs/specs/STATE.md` a fine attività con evidenze e comandi eseguiti.

## 2. Vincoli Non Negoziabili
- **Zero riscritture**: mantieni l'architettura a plugin/canali/server esistente e la retrocompatibilità `Item` (`tourl`/`fromurl`/`tojson`/`fromjson`).
- **Zero nuove dipendenze non-Kodi**: solo stdlib Python 3, moduli già vendored compatibili con Python 3.8–3.12+ o API ufficiali Kodi (`xbmcvfs`, `xbmc.Monitor`, `xbmcgui.ListItem.getVideoInfoTag()`).
- **Main Thread Safe**: nessun HTTP senza `timeout`, nessuno `sleep()` non cooperativo in loop di servizio (`Monitor.waitForAbort()`), nessun thread pool illimitato.
- **Dialog Safety**: ogni `dialog_progress` / `dialog_progress_bg` deve essere chiuso in un blocco `try...finally`.
- **Security & Privacy**: nessun `eval`/`exec` su input esterni o file non fidati; nessuna propagazione di cookie/token nei log; nessuna scrittura file fuori dalla directory di destinazione configurata.

## 3. Criteri di Verifica per Accettare un Fix
- Test unitario riproducibile in `tests/` che riproduce il bug e passa dopo il fix.
- `ruff check` senza nuovi errori nei file toccati.
- Nessuna regressione sui contratti in `docs/specs/CONTRACTS.md`.
