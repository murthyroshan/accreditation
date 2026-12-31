"""Disposable parser. Never accepts Python objects from the child."""

import json
import os
import subprocess
import sys
from pathlib import Path


def process(path, key, period, cache):
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "ACC_OFFLINE",
            "ACC_LEDGER",
            "ACC_DAILY_CALLS",
            "TESSERACT_CMD",
            "GEMINI_MODEL",
        )
        if k in os.environ
    }
    env.update(
        TMPDIR=str(path.parent),
        ACC_INSTITUTION="worker",
        OPENBLAS_NUM_THREADS="1",
        OMP_THREAD_LIMIT="1",
    )
    if (
        os.getenv("ACC_ALLOW_DOCUMENT_TRANSFER") == "1"
        and env.get("ACC_OFFLINE") != "1"
    ):
        env["GEMINI_API_KEY"] = os.getenv("GEMINI_API_KEY", "")
    try:
        result = subprocess.run(
            [
                sys.executable,
                __file__,
                str(path.resolve()),
                key,
                *map(str, period),
                str(cache),
            ],
            env=env,
            timeout=55,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("Evidence could not be processed safely") from exc


if __name__ == "__main__":
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
        resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024**2, 1536 * 1024**2))
        resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024**2, 32 * 1024**2))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from datetime import date

    import ingestion

    path = Path(sys.argv[1])
    data = path.read_bytes()
    ingestion.validate(path.name, data)
    import engine
    import review

    engine.CACHE_DIR = Path(sys.argv[5])
    key = sys.argv[2]
    period = tuple(map(date.fromisoformat, sys.argv[3:5]))
    output = json.dumps(
        review.read_document(
            path.name,
            data,
            path.suffix.lower(),
            key,
            engine.load_packs()[key],
            period,
            {},
        )
    )
    if len(output) > 4000000:
        raise ValueError("Excessive extracted text")
    print(output)
