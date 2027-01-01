"""Start the app with one command, after checking what it needs.

  python run.py            check, then start on http://localhost:8000
  python run.py --phone    also let a phone on the same Wi-Fi open the phone check (and nothing else)
  python run.py --rehearse with no internet: the Judge Lab and the map's example questions, on recorded answers
  python run.py --check    check only

It never prints a key: it only says whether each one is set.
"""
import importlib.util
import os
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app"
PACKAGES = {"fastapi": "fastapi", "uvicorn": "uvicorn", "multipart": "python-multipart", "pymupdf": "pymupdf",
            "yaml": "pyyaml", "google.genai": "google-genai", "rapidfuzz": "rapidfuzz", "PIL": "pillow",
            "hindsight_client": "hindsight-client"}


def env_keys() -> dict:
    """Keys from app/.env and the environment; values are only tested for being non-empty."""
    found = {}
    p = APP / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                found[k.strip()] = bool(v.strip())
    for k in ("GEMINI_API_KEY", "HINDSIGHT_API_KEY"):
        found[k] = found.get(k, False) or bool(os.environ.get(k, "").strip())
    return found


def check() -> bool:
    ok = True
    if sys.version_info < (3, 10):
        print(f"[!] Python {sys.version.split()[0]} found; 3.10 or newer is needed.")
        ok = False
    else:
        print(f"[ok] Python {sys.version.split()[0]}")
    missing = []
    for mod, pkg in PACKAGES.items():
        try:
            found = importlib.util.find_spec(mod) is not None
        except ModuleNotFoundError:   # a parent package such as google is absent
            found = False
        if not found:
            missing.append(pkg)
    if missing:
        print(f"[!] Missing packages: {', '.join(missing)}\n    Install with: pip install -r requirements.txt")
        ok = False
    else:
        print("[ok] Packages installed")
    keys = env_keys()
    print(f"[{'ok' if keys['GEMINI_API_KEY'] else '!'}] GEMINI_API_KEY is {'set' if keys['GEMINI_API_KEY'] else 'not set'}"
          + ("" if keys["GEMINI_API_KEY"] else ": new documents cannot be checked (the shipped batches still work "
                                               "from saved verdicts)"))
    print(f"[{'ok' if keys['HINDSIGHT_API_KEY'] else '!'}] HINDSIGHT_API_KEY is "
          f"{'set' if keys['HINDSIGHT_API_KEY'] else 'not set'}"
          + ("" if keys["HINDSIGHT_API_KEY"] else ": rulings are kept locally and nothing is settled from memory"))
    if not (keys["GEMINI_API_KEY"] and keys["HINDSIGHT_API_KEY"]):
        print("    Put the keys in app/.env as GEMINI_API_KEY=... and HINDSIGHT_API_KEY=...")
    return ok


def lan_address() -> str:
    """This machine's address on its own network. Connecting a datagram socket picks the route; nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


if __name__ == "__main__":
    ready = check()
    if "--check" in sys.argv:
        sys.exit(0 if ready else 1)
    if "--rehearse" in sys.argv:   # needs no keys
        print("Offline rehearsal on http://localhost:8765  (Ctrl+C to stop)")
        sys.exit(subprocess.call([sys.executable, str(APP / "rehearse.py")]))
    if not ready:
        sys.exit("Fix the items marked [!] above, then run this again.")
    args, env = [], dict(os.environ)
    if "--phone" in sys.argv:
        ip = lan_address()
        if not ip or ip.startswith("127."):
            sys.exit("This machine is not on a network, so a phone cannot reach it.")
        args = ["--host", "0.0.0.0"]
        env.setdefault("PHONE_URL", f"http://{ip}:8000")
        print("Phone check on: a phone on the same Wi-Fi can open it from the QR code on the review desk.")
        print("Windows may ask to allow Python on private networks. Other devices can reach the phone check only.")
    print("Starting on http://localhost:8000  (Ctrl+C to stop)")
    sys.exit(subprocess.call([sys.executable, "-m", "uvicorn", "main:app", "--port", "8000", *args], cwd=APP, env=env))
