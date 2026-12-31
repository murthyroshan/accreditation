"""Run with private server stopped. Snapshot one tenant into a new directory."""
import shutil
import sqlite3
from pathlib import Path


def backup(source: Path, target: Path):
    target.mkdir(mode=0o700)
    with sqlite3.connect((source / "desk.db").resolve().as_uri() + "?mode=ro", uri=True) as db:
        with sqlite3.connect(target / "desk.db") as dest:
            db.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RuntimeError("Snapshot integrity check failed")
    if (source / "uploads").exists():
        shutil.copytree(source / "uploads", target / "uploads")


if __name__ == "__main__":
    import sys
    backup(Path(sys.argv[1]), Path(sys.argv[2]))
