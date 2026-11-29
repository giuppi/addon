# -*- coding: utf-8 -*-
"""Milestone 6 (C2-01) unit & contract tests: db.sqlite WAL, thread safety, recovery & bounded cache."""

import sqlite3
import threading


def test_nested_dict_sqlite_concurrent_access_and_close_no_race(tmp_path):
    """Concurrent reads/writes on core.db tables while another thread calls close() must not raise."""
    import core

    db_file = str(tmp_path / "race.sqlite")
    test_db = core.create_db(db_file)
    errors = []
    stop_event = threading.Event()

    def _worker(idx):
        table = "t_%d" % (idx % 3)
        try:
            for i in range(40):
                if stop_event.is_set():
                    break
                test_db[table]["k_%d_%d" % (idx, i)] = {"v": i}
                _ = test_db[table].get("k_%d_%d" % (idx, i))
        except Exception as exc:
            errors.append(exc)

    def _closer():
        try:
            for _ in range(25):
                test_db.close()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
    closer = threading.Thread(target=_closer)
    for t in threads:
        t.start()
    closer.start()
    for t in threads:
        t.join(timeout=15)
    stop_event.set()
    closer.join(timeout=15)
    test_db.close()

    assert errors == [], f"Concurrent db access/close raised errors: {errors!r}"


def test_sqlitedict_uses_wal_normal_sync_and_bounded_cache(tmp_path):
    """core.create_db must open SQLite in WAL mode, synchronous != OFF (0), and cap RAM cache."""
    import core

    db_file = str(tmp_path / "wal.sqlite")
    test_db = core.create_db(db_file)
    try:
        tbl = test_db["tmdb_cache"]
        for i in range(400):
            tbl["key_%d" % i] = {"idx": i, "payload": "x" * 64}

        # Check RAM cache is bounded (<= 256)
        assert len(tbl.cache) <= 256, f"Unbounded RAM cache: {len(tbl.cache)} entries"

        # Check SQLite PRAGMAs on the underlying connection
        jm_row = tbl.conn.select_one("PRAGMA journal_mode")
        sync_row = tbl.conn.select_one("PRAGMA synchronous")
        busy_row = tbl.conn.select_one("PRAGMA busy_timeout")

        assert jm_row and str(jm_row[0]).lower() == "wal"
        assert sync_row and int(sync_row[0]) >= 1, f"PRAGMA synchronous must not be OFF(0), got {sync_row}"
        assert busy_row and int(busy_row[0]) >= 5000

        # Deleting a key present in SQLite but evicted from RAM cache must NOT raise KeyError
        assert "key_0" not in tbl.cache
        del tbl["key_0"]
        assert tbl.get("key_0") is None
    finally:
        test_db.close()


def test_db_auto_recovers_from_corrupted_sqlite_file(tmp_path):
    """Opening a corrupted db.sqlite must quarantine it and recreate a clean working database."""
    import core

    db_file = tmp_path / "corrupt.sqlite"
    db_file.write_bytes(b"NOT A VALID SQLITE DATABASE HEADER" * 20)

    test_db = core.create_db(str(db_file))
    try:
        test_db["viewed"]["12345"] = 420
        assert test_db["viewed"].get("12345") == 420
    finally:
        test_db.close()

    # Corrupted file must have been quarantined
    corrupt_backups = list(tmp_path.glob("corrupt.sqlite.corrupt.*"))
    assert len(corrupt_backups) == 1

    # Fresh SQLite connection must read the recreated DB cleanly
    with sqlite3.connect(str(db_file)) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    assert "viewed" in tables
