"""Durable daily SDK operation cap. Default zero, including after a restart."""

import os
import sqlite3
import time


def reserve(service):
    if not os.getenv("ACC_INSTITUTION"):
        return
    limit = int(os.getenv("ACC_DAILY_CALLS", "0"))
    if os.getenv("ACC_OFFLINE") == "1" or limit <= 0:
        raise RuntimeError("Provider disabled")
    with sqlite3.connect(os.environ["ACC_LEDGER"]) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS calls(day INTEGER PRIMARY KEY,n INTEGER)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS circuit(service TEXT PRIMARY KEY,until REAL)"
        )
        day = int(time.time() // 86400)
        if db.execute(
            "SELECT 1 FROM circuit WHERE service=? AND until>?", (service, time.time())
        ).fetchone():
            raise RuntimeError("Provider cooling down")
        db.execute("INSERT OR IGNORE INTO calls VALUES(?,0)", (day,))
        if not db.execute(
            "UPDATE calls SET n=n+1 WHERE day=? AND n<?", (day, limit)
        ).rowcount:
            raise RuntimeError("Provider budget exhausted")


def trip(service):
    if os.getenv("ACC_INSTITUTION") and os.getenv("ACC_LEDGER"):
        with sqlite3.connect(os.environ["ACC_LEDGER"]) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS circuit(service TEXT PRIMARY KEY,until REAL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO circuit VALUES(?,?)",
                (service, time.time() + 60),
            )
