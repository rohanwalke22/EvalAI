"""EvalAI — One-command local launcher.

Starts the EvalAI backend and serves the offline-capable web UI at:
    http://127.0.0.1:8000

No API keys, Node.js, or internet connection required.
"""

import os
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load simple .env file if present (without extra dependencies)
env_path = ROOT / ".env"
if env_path.exists():
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def main() -> None:
    import uvicorn

    host = os.environ.get("EVALAI_HOST", "127.0.0.1")
    port = int(os.environ.get("EVALAI_PORT", "8000"))
    no_browser = "--no-browser" in sys.argv

    url = f"http://{host}:{port}"
    print("=" * 60)
    print("  EvalAI — Universal AI Evaluation & Benchmarking Platform")
    print(f"  Running locally at: {url}")
    print("  Mode: Local-first / Zero-budget (DEMO & Manual ready)")
    print("  Press Ctrl+C to stop.")
    print("=" * 60)

    if not no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    uvicorn.run("backend.app:app", host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
