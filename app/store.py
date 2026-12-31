"""SQLite store: documents checked, how each was routed, reviewer rulings, and the audit trail.

Hindsight holds the memory the agent recalls from. This file holds the system of record:
the exact ruling a recalled memory points back to, so every automatic decision can be cited and undone.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(__file__).parent / "accreditation.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT, institution TEXT, department TEXT,
  memory_on INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, file TEXT, sha TEXT, title TEXT,
  engine_verdict TEXT, defect_class TEXT, reason TEXT, quote TEXT, page INTEGER, explanation TEXT,
  route TEXT,            -- clean | rule | review | memory
  decision TEXT,         -- accept | reject | escalate | NULL while waiting
  decision_reason TEXT, cited_ruling TEXT, recall_score REAL, recall_note TEXT, undone INTEGER DEFAULT 0,
  belief TEXT DEFAULT '',    -- Hindsight's own consolidated belief behind an automatic settlement, as JSON
  judgement TEXT DEFAULT '');  -- Hindsight's judgement on whether an earlier ruling fits this document, as JSON
CREATE TABLE IF NOT EXISTS rulings (
  id TEXT PRIMARY KEY, institution TEXT, department TEXT, defect_class TEXT, decision TEXT, reason TEXT,
  quote TEXT, source_file TEXT, standing INTEGER, active INTEGER DEFAULT 1, superseded_by TEXT,
  in_memory INTEGER DEFAULT 0, created REAL,
  source_explanation TEXT DEFAULT '',   -- what the ruled document said about its own defect, if anything
  overturned INTEGER DEFAULT 0,         -- automatic settlements from this ruling that a reviewer undid
  scope TEXT DEFAULT 'institution',     -- institution | department | document
  metric TEXT DEFAULT '');              -- the metric the ruled document was submitted under
CREATE TABLE IF NOT EXISTS directives (
  id INTEGER PRIMARY KEY AUTOINCREMENT, institution TEXT, name TEXT, content TEXT, active INTEGER DEFAULT 1,
  hindsight_id TEXT DEFAULT '', created REAL,
  department TEXT DEFAULT '',     -- the instruction applies to documents from this department (blank = any)
  defect_class TEXT DEFAULT '');  -- and to this defect (blank = any)
CREATE TABLE IF NOT EXISTS rulebook_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, institution TEXT, content TEXT, seen_at REAL);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS upload_sets (    -- a college's own files, uploaded in bulk and checked as a batch
  id TEXT PRIMARY KEY, institution TEXT, department TEXT, metric TEXT, files INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS fairness_checks (  -- was a pair of opposite rulings really the same situation?
  institution TEXT, ruling_a TEXT, ruling_b TEXT, same INTEGER, why TEXT, created REAL);
CREATE TABLE IF NOT EXISTS fairness_resolutions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, institution TEXT, ruling_a TEXT, ruling_b TEXT, action TEXT, reason TEXT,
  new_ruling TEXT, judge_name TEXT, created REAL);
CREATE TABLE IF NOT EXISTS college_rulings (  -- the two fictional colleges each visitor of the Judge Lab gets for a day
  session TEXT, college TEXT, revision INTEGER, decision TEXT, reason TEXT, in_memory INTEGER, created REAL,
  PRIMARY KEY(session, college, revision));
CREATE TABLE IF NOT EXISTS circulars (        -- a reading of a circular; applied_at is empty until a person applies it
  id INTEGER PRIMARY KEY AUTOINCREMENT, institution TEXT, ref TEXT, text TEXT, analysis TEXT, new_ruling TEXT,
  created REAL, applied_at REAL);
"""


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    con.execute("PRAGMA foreign_keys=ON")
    con.row_factory = sqlite3.Row
    return con


def init() -> None:
    with _lock, db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        con.execute("CREATE INDEX IF NOT EXISTS item_digest ON items(sha)")
        con.execute("CREATE INDEX IF NOT EXISTS ruling_scope ON rulings(institution,active,defect_class)")
        # columns added after the first release, for databases made before them
        for table, col in (("items", "category"), ("items", "judgement"), ("items", "page_text"), ("rulings", "source_text"),
                           ("items", "resubmission"), ("items", "activity_date"), ("items", "img_hash"),
                           ("items", "double_claim"), ("items", "settled_by"),
                           ("items", "unsettled_at"), ("rulings", "origin"), ("rulings", "origin_ref"),
                           ("rulings", "judge_name"), ("rulings", "policy_version"), ("rulings", "category")):
            if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT DEFAULT ''")
        con.commit()


def q(sql: str, args: tuple = ()) -> list[dict]:
    if conn := getattr(_local, "connection", None):
        return [dict(r) for r in conn.execute(sql, args)]
    with _lock, db() as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def x(sql: str, args: tuple = ()) -> int:
    if conn := getattr(_local, "connection", None):
        return conn.execute(sql, args).lastrowid
    with _lock, db() as con:
        cur = con.execute(sql, args)
        con.commit()
        return cur.lastrowid


def meta_get(k: str, default: str | None = None) -> str | None:
    r = q("SELECT v FROM meta WHERE k=?", (k,))
    return r[0]["v"] if r else default


def meta_set(k: str, v: str) -> None:
    x("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


def audit(actor: str, action: str, **detail) -> None:
    x("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)",
      (time.time(), actor, action, json.dumps(detail, ensure_ascii=False)))


def next_ruling_id() -> str:
    n = int(meta_get("ruling_seq", "0")) + 1
    meta_set("ruling_seq", str(n))
    return f"R-{n:03d}"


# ---------------- the saved demo: a hosted copy that restarts with an empty disk opens with something in it ----------------
SEED = Path(__file__).parent / "demo_seed.json"
SEEDED = ("meta", "runs", "items", "rulings", "audit")


def save_seed() -> None:
    SEED.write_text(json.dumps({t: q(f"SELECT * FROM {t}") for t in SEEDED}, ensure_ascii=False, indent=0), "utf-8")


def load_seed() -> bool:
    """Fill an untouched database with the saved demo. Its memory lives in the Hindsight bank it was recorded with,
    so this is only for the account that holds that bank (DEMO_SEED=1). A database anyone has used is left alone."""
    if not SEED.exists() or q("SELECT 1 FROM meta LIMIT 1") or q("SELECT 1 FROM runs LIMIT 1"):
        return False
    for table, rows in json.loads(SEED.read_text("utf-8")).items():
        if table not in SEEDED:
            continue
        have = {r["name"] for r in q(f"PRAGMA table_info({table})")}
        for r in rows:
            cols = [c for c in r if c in have]
            x(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", tuple(r[c] for c in cols))
    return True

# A private request can group the existing review helpers in one SQLite commit.
from contextlib import contextmanager
_local = threading.local()


@contextmanager
def transaction():
    if getattr(_local, "connection", None):
        raise RuntimeError("Nested write transaction")
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _local.connection = connection
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        _local.connection = None
        connection.close()


def migrate_private():
    """Rebuild only the private desk table, preserving all legacy extension columns."""
    with transaction() as con:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Unsupported private schema")
        if version == 0:
            for table, field, target in (("runs", "batch TEXT", "batch TEXT NOT NULL REFERENCES upload_sets(id)"),
                                         ("items", "run_id INTEGER", "run_id INTEGER NOT NULL REFERENCES runs(id)")):
                ddl = con.execute("SELECT sql FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
                if field not in ddl:
                    raise RuntimeError("Unrecognized schema; restore a verified snapshot")
                con.execute(ddl.replace("CREATE TABLE "+table, "CREATE TABLE new_"+table, 1).replace(field,target,1))
                con.execute(f"INSERT INTO new_{table} SELECT * FROM {table}")
                con.execute(f"DROP TABLE {table}")
                con.execute(f"ALTER TABLE new_{table} RENAME TO {table}")
            con.execute("CREATE UNIQUE INDEX unique_document ON items(sha)")
            con.execute("CREATE UNIQUE INDEX unique_submission ON runs(batch)")
            con.execute("CREATE INDEX pending_ruling ON items(cited_ruling,decision)")
            con.execute("PRAGMA user_version=1")
        con.execute("CREATE TABLE IF NOT EXISTS sync_jobs(rid TEXT PRIMARY KEY REFERENCES rulings(id), "
                    "operation TEXT NOT NULL, attempts INTEGER DEFAULT 0, retry_at REAL DEFAULT 0)")
        if con.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Private integrity failure")
