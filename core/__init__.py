# -*- coding: utf-8 -*-

import os
import sqlite3
import sys
import threading
import time

# Appends the main plugin dir to the PYTHONPATH if an internal package cannot be imported.
# Examples: In Plex Media Server all modules are under "Code.*" package, and in Enigma2 under "Plugins.Extensions.*"
try:
    import core  # noqa: F401
except Exception:
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Connect to database
from . import filetools
from platformcode import config, logger
from collections import defaultdict
from lib.sqlitedict import SqliteDict


def _quarantine_corrupt_db(path):
    """Move a corrupted SQLite file (and WAL/SHM sidecars) aside so a clean DB can be created."""
    ts = int(time.time())
    for suffix in ("", "-wal", "-shm"):
        src = path + suffix
        if not os.path.exists(src):
            continue
        dst = "%s.corrupt.%d%s" % (path, ts, suffix)
        try:
            os.replace(src, dst)
        except Exception:
            try:
                os.remove(src)
            except Exception:
                pass


class nested_dict_sqlite(defaultdict):
    """Thread-safe defaultdict whose default_factory receives the table key."""

    def __init__(self, default_factory):
        super(nested_dict_sqlite, self).__init__(default_factory)
        self._lock = threading.RLock()

    def __getitem__(self, key):
        with self._lock:
            return super(nested_dict_sqlite, self).__getitem__(key)

    def __missing__(self, key):
        with self._lock:
            if key in self:
                return dict.__getitem__(self, key)
            value = self.default_factory(key)
            dict.__setitem__(self, key, value)
            return value

    def close(self):
        with self._lock:
            for key in list(self.keys()):
                try:
                    dict.__getitem__(self, key).close()
                except Exception:
                    pass
            self.clear()


def create_db(path, journal_mode="WAL", timeout=15, cache_max_size=256):
    """Create a thread-safe WAL-backed nested_dict_sqlite with corrupt-DB auto-recovery."""
    def _open_table(table):
        try:
            return SqliteDict(
                path,
                table,
                'c',
                autocommit=True,
                journal_mode=journal_mode,
                timeout=timeout,
                cache_max_size=cache_max_size,
            )
        except sqlite3.DatabaseError as exc:
            logger.error("Corrupted SQLite database %s (%s): quarantining and recreating" % (path, exc))
            _quarantine_corrupt_db(path)
            return SqliteDict(
                path,
                table,
                'c',
                autocommit=True,
                journal_mode=journal_mode,
                timeout=timeout,
                cache_max_size=cache_max_size,
            )

    return nested_dict_sqlite(_open_table)


db_name = filetools.join(config.get_data_path(), "db.sqlite")
db = create_db(db_name)
