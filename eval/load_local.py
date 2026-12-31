"""Read-only concurrency smoke test in a temporary private instance."""
import hashlib
import json
import os
import secrets
import tempfile
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import private

token = secrets.token_hex(32)
with tempfile.TemporaryDirectory() as root:
    os.environ.update(ACC_ROOT=root, ACC_INSTITUTION="Fixture", ACC_OFFLINE="1",
                      ACC_USERS=json.dumps({"benchmark": {"role": "reviewer", "institution": "Fixture",
                                            "digest": hashlib.sha256(token.encode()).hexdigest()}}))
    with TestClient(private.create()) as client:
        def measure(_):
            t = time.perf_counter()
            response = client.get("/api/queue", headers={"Authorization": "Bearer " + token})
            assert response.status_code == 200
            return (time.perf_counter() - t) * 1000

        with ThreadPoolExecutor(max_workers=8) as pool:
            times = sorted(pool.map(measure, range(80)))
            print("80 empty queue reads, 8 threads, p50 %.2f ms p95 %.2f ms" % (times[39], times[75]))
