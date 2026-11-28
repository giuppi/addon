# Stream4Me Headless Health Check Report

## Summary
- **channels.json**: VALID (direct=39, findhost=5, errors=0)
- **channels/**: 50/58 healthy (active=24, degraded=8)
- **servers/**: 120/128 healthy (active=110, degraded=8)

## Degraded Channels (8)
| ID | Active | Category | Detail |
| :--- | :--- | :--- | :--- |
| `animeuniverse` | `False` | `missing_domain` | KeyError: 'animeuniverse' |
| `discoveryplus` | `True` | `network_at_import` | _OfflineNetworkBlocked: E_OFFLINE_NETWORK_BLOCKED: network I/O at import time |
| `guardaserieclick` | `False` | `missing_domain` | KeyError: 'guardaserieclick' |
| `ilgeniodellostreaming` | `False` | `missing_domain` | KeyError: 'ilgeniodellostreaming' |
| `italiaserie` | `False` | `missing_domain` | KeyError: 'italiaserie' |
| `mediasetplay` | `True` | `network_at_import` | _OfflineNetworkBlocked: E_OFFLINE_NETWORK_BLOCKED: network I/O at import time |
| `streamtime` | `False` | `missing_domain` | KeyError: 'streamtime' |
| `youtube_channel` | `True` | `orphan_file` | Missing .json metadata |

## Degraded Servers (8)
| ID | Active | Category | Detail |
| :--- | :--- | :--- | :--- |
| `clicknupload` | `True` | `syntax_error` | SyntaxError: name 'excption' is used prior to global declaration (clicknupload.py, line 64) |
| `gamovideo` | `True` | `import_error` | ImportError: cannot import name 'alfaresolver_py3' from 'lib' (C:\Users\giuppi\Desktop\progetti\addon\lib\__init__.py) |
| `netutv` | `False` | `schema_error` | Missing or invalid field 'id' (expected str) |
| `okru` | `True` | `schema_error` | Missing or invalid field 'id' (expected str) |
| `unsupported` | `False` | `orphan_file` | Missing .py implementation |
| `uploadedto` | `True` | `schema_error` | Missing or invalid field 'id' (expected str) |
| `vimpleru` | `True` | `schema_error` | Missing or invalid field 'id' (expected str) |
| `vshare` | `True` | `schema_error` | Missing or invalid field 'id' (expected str) |
