# BLUEPRINT.md — Perimetro, Inventario e Obiettivi

## 1. Identità del Progetto
- **Addon ID**: `plugin.video.s4me` (`Stream4Me BETA`, v1.7.8 in `addon.xml:2`).
- **Tipo**: Video plugin + context menu + background service per Kodi (`addon.xml:10-42`).
- **Licenza**: GNU GPL v3 (`LICENSE`, `addon.xml:37`).
- **Target Runtime**: Kodi 19–22 (Python 3.8–3.12+).

## 2. Inventario Funzionalità Core (Evidenze Reali)
| Funzionalità | Moduli Principali | Stato Osservato |
| :--- | :--- | :--- |
| **Entrypoint & Routing** | `default.py`, `platformcode/launcher.py` | Routing via `Item.tourl()`/`fromurl()` su `sys.argv[2]` |
| **Navigazione Canali** | `channelselector.py`, `channels/*.py` (58 `.py`, 57 `.json`) | Caricamento dinamico JSON+modulo, filtri per categoria/lingua |
| **Tiny Mode** | `resources/settings.xml:143`, `channelselector.py:72-73,148-155,200` | Lista piatta dei 10 canali marcati `"tiny": true` in `channels/*.json` |
| **Ricerca Globale** | `specials/search.py`, `specials/globalsearch.py` | Ricerca multi-canale parallela (`ThreadPoolExecutor`) + TMDB + UI `WindowXML` |
| **Risoluzione Server** | `core/servertools.py`, `servers/*.py` (127 file), `servers/debriders/` | Matching regex/pattern, `test_video_exists()`, `get_video_url()`, check link |
| **Videoteca Locale & Kodi** | `core/videolibrarytools.py`, `specials/videolibrary.py`, `platformcode/xbmc_videolibrary.py` | `.nfo` JSON-backed, `.strm`, sync watched bidirezionale, auto-update in `service.py` |
| **Preferiti & Segnalibri** | `specials/favorites.py`, `specials/addonfavorites.py` | Lettura/scrittura `special://profile/favourites.xml` e liste JSON |
| **Download & HLS** | `core/downloader.py`, `core/downloadtools.py`, `core/hlsdl.py`, `specials/downloads.py` | Download multi-connessione HTTP + HLS (`ffmpeg` o segmenti `.ts` + AES-128 + sidecar `.hlsdl`) |
| **Aggiornamento Domini** | `channels.json`, `platformcode/config.py:112-131`, `tools/updateDomains.py`, `.github/workflows/updateDomains*.yml` | Lista statica `direct` + `findhost`, cron giornaliero GitHub Actions |
| **Segna come già visto** | `platformcode/xbmc_videolibrary.py:23-113`, `service.py:423-425` | Polling playback in thread dedicato + listener `VideoLibrary.OnUpdate` |
| **Menu Contestuale** | `contextmenu.py`, `platformcode/contextmenu/*.py`, `platformcode/shortcuts.py` | Menu contestuale globale Kodi (`kodi.context.item`) + menu item addon |
| **Auto-Update & DoH** | `platformcode/updater.py`, `core/resolverdns.py`, `lib/doh.py` | Patch incrementali da GitHub API + DNS-over-HTTPS (Cloudflare/Google/LibreDNS) |

## 3. Obiettivi di Stabilità (Target)
1. **Zero Freeze UI**: eliminare richieste HTTP senza timeout, thread non limitati e `sleep()` bloccanti.
2. **Compatibilità Kodi 21/22 (Python 3.11–3.12+)**: risolvere il shadowing di `lib/` (`lib/reprlib`), la rottura bytecode di `lib/js2py` e la deprecazione `listitem.setInfo()` / `xbmc.translatePath`.
3. **Resilienza Dialoghi & Errori**: `try...finally` su tutti i `DialogProgress*`, rimozione bare `except:` nei moduli core, messaggi errore chiari.
4. **Hardening Sicurezza**: sanitizzazione path download, confinamento `eval`/`exec`, scrubbing log (cookie/token), verifica SSL esplicita.
5. **Testabilità Headless**: suite `pytest` + stub `xbmc*` + `ruff` funzionante in locale e CI senza rete né Kodi.

## 4. Non-Goal
- Riscrittura architetturale dell'addon o sostituzione del formato `Item`.
- Migrazione a librerie asincrone (`asyncio`/`aiohttp`) incompatibili con i callback sincroni di Kodi.
- Refactoring massivo di tutti i 58 canali e 127 server nella prima fase (verranno migrati progressivamente tramite contratti e adapter in `core/`).
- Supporto Python 2 (Kodi 18 Leia è EOL; mantenere solo compatibilità Python 3.8–3.12+).
