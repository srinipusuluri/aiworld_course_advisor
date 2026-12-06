"""Long-term memory (profile + last recommendations + thread registry) and the LangGraph checkpointer.

`Memory` is the interface the agent depends on; SqliteMemory is the dev implementation. A DynamoDB version only has to
implement the same methods (and return a DynamoDB checkpointer from `checkpointer`).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Protocol

from . import config
from .state import StudentProfile


class Memory(Protocol):
    checkpointer: object

    def load_profile(self, student_id: str) -> StudentProfile | None: ...
    def save_profile(self, student_id: str, profile: StudentProfile) -> None: ...
    def load_recommendations(self, student_id: str) -> list[dict]: ...
    def save_recommendations(self, student_id: str, recs: list[dict]) -> None: ...
    def register_thread(self, student_id: str, thread_id: str) -> None: ...
    def threads(self, student_id: str) -> list[str]: ...
    def forget(self, student_id: str) -> dict: ...
    def close(self) -> None: ...


class SqliteMemory:
    def __init__(self, profile_db: str | Path | None = None, checkpoint_db: str | Path | None = None):
        from langgraph.checkpoint.sqlite import SqliteSaver
        self._pdb = str(profile_db or config.profile_path())
        self._cdb = str(checkpoint_db or config.checkpoint_path())
        for p in (self._pdb, self._cdb):
            Path(p).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._pdb, check_same_thread=False)
        self._conn.execute("PRAGMA secure_delete=ON")   # forget(): overwrite deleted rows instead of leaving them in free pages
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS profiles (student_id TEXT PRIMARY KEY, profile TEXT NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS recs (student_id TEXT PRIMARY KEY, recs TEXT NOT NULL, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS threads (thread_id TEXT PRIMARY KEY, student_id TEXT NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS threads_student ON threads(student_id);
        """)
        self._cconn = sqlite3.connect(self._cdb, check_same_thread=False)
        self._cconn.execute("PRAGMA secure_delete=ON")
        self.checkpointer = SqliteSaver(self._cconn)

    def _q(self, sql, args=()):
        with self._lock:
            cur = self._conn.execute(sql, args)
            self._conn.commit()
            return cur.fetchall()

    # profile ----------------------------------------------------------------
    def load_profile(self, student_id):
        r = self._q("SELECT profile FROM profiles WHERE student_id=?", (student_id,))
        return StudentProfile.model_validate_json(r[0][0]) if r else None

    def save_profile(self, student_id, profile):
        self._q("INSERT OR REPLACE INTO profiles VALUES (?,?,?)", (student_id, profile.model_dump_json(), time.time()))

    def load_recommendations(self, student_id):
        r = self._q("SELECT recs FROM recs WHERE student_id=?", (student_id,))
        return json.loads(r[0][0]) if r else []

    def save_recommendations(self, student_id, recs):
        self._q("INSERT OR REPLACE INTO recs VALUES (?,?,?)", (student_id, json.dumps(recs), time.time()))

    # threads ----------------------------------------------------------------
    def register_thread(self, student_id, thread_id):
        # first registration wins: never re-assign a thread to another student (INSERT OR REPLACE would hand it over)
        self._q("INSERT INTO threads VALUES (?,?,?) ON CONFLICT(thread_id) DO UPDATE SET updated=excluded.updated "
                "WHERE threads.student_id=excluded.student_id", (thread_id, student_id, time.time()))

    def threads(self, student_id):
        return [r[0] for r in self._q("SELECT thread_id FROM threads WHERE student_id=? ORDER BY updated DESC", (student_id,))]

    def owner_of(self, thread_id: str) -> str | None:
        r = self._q("SELECT student_id FROM threads WHERE thread_id=?", (thread_id,))
        return r[0][0] if r else None

    # erase ------------------------------------------------------------------
    def forget(self, student_id):
        tids = self.threads(student_id)
        for t in tids:
            self.checkpointer.delete_thread(t)
        n_prof = len(self._q("SELECT 1 FROM profiles WHERE student_id=?", (student_id,)))
        self._q("DELETE FROM profiles WHERE student_id=?", (student_id,))
        self._q("DELETE FROM recs WHERE student_id=?", (student_id,))
        self._q("DELETE FROM threads WHERE student_id=?", (student_id,))
        try:   # SqliteSaver runs in WAL mode: fold the WAL back so deleted pages don't linger in checkpoints.sqlite-wal
            with self._lock:
                self._cconn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        return {"threads_deleted": len(tids), "profile_deleted": bool(n_prof)}

    def close(self):
        with self._lock:
            self._conn.close()
            self._cconn.close()
