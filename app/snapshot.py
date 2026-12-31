"""Run with private server stopped. Snapshot one tenant into a new directory."""

import shutil
import sqlite3
from pathlib import Path


def backup(source: Path, target: Path):
    target.mkdir(mode=0o700, parents=True)
    with (
        sqlite3.connect(
            (source / "desk.db").resolve().as_uri() + "?mode=ro", uri=True
        ) as db,
        sqlite3.connect(target / "desk.db") as dest,
    ):
        db.backup(dest)
        if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise RuntimeError("Snapshot integrity check failed")
        if dest.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Snapshot contains dangling references")
    if (source / "usage.db").exists():
        with (
            sqlite3.connect(source / "usage.db") as usage,
            sqlite3.connect(target / "usage.db") as saved,
        ):
            usage.backup(saved)
    if (source / "uploads").exists():
        shutil.copytree(source / "uploads", target / "uploads")


if __name__ == "__main__":
    import sys

    backup(Path(sys.argv[1]), Path(sys.argv[2]))
