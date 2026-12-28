"""EvalAI quick start: open the app and measure your local Ollama model.

Double-click START_EVALAI.bat (Windows), or run:  python quickstart.py
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx

import run  # noqa: F401  (adds the project to sys.path and loads .env)

SUITE_ID = "suite_core_starter"
OLLAMA_DOWNLOAD = "https://ollama.com/download"


class Stop(Exception):
    """A problem we can explain to the user in plain words."""


def say(text: str = "") -> None:
    print(text, flush=True)


def client(base_url: str, timeout: float = 30.0) -> httpx.Client:
    # trust_env=False: never send localhost traffic through a system proxy
    return httpx.Client(base_url=base_url, timeout=timeout, trust_env=False)


# ---------------------------------------------------------------- EvalAI server

def is_evalai(url: str) -> bool:
    try:
        with client(url, 2.0) as c:
            return c.get("/api/meta").json().get("name", "").startswith("EvalAI")
    except Exception:
        return False


def port_is_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.connect(("127.0.0.1", port))
            return False
        except OSError:
            return True


def start_server():
    """Return (url, thread). thread is None if EvalAI was already running."""
    first = int(os.environ.get("EVALAI_PORT", "8000"))
    for port in range(first, first + 10):
        url = f"http://127.0.0.1:{port}"
        if is_evalai(url):
            return url, None
        if port_is_free(port):
            break
    else:
        raise Stop(f"Ports {first}-{first + 9} are all busy. Restart your laptop and try again.")

    import uvicorn

    server = uvicorn.Server(
        uvicorn.Config("backend.app:app", host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(150):
        if is_evalai(url):
            return url, thread
        if not thread.is_alive():
            break
        time.sleep(0.2)
    raise Stop("EvalAI could not start. Scroll up to see the error.")


def ollama_connection(app: httpx.Client) -> dict:
    """Use the saved Ollama connection; create one if it was deleted."""
    conns = app.get("/api/connections").raise_for_status().json()["connections"]
    found = [c for c in conns if c["provider_type"] == "ollama"]
    for conn in found:
        if conn["id"] == "conn_ollama_local":
            return conn
    if found:
        return found[0]
    reply = app.post(
        "/api/connections",
        json={"name": "Local Ollama", "provider_type": "ollama", "model_name": "llama3.2:1b"},
    )
    return reply.raise_for_status().json()


# ---------------------------------------------------------------------- Ollama

def find_ollama() -> str | None:
    exe = shutil.which("ollama")
    if exe:
        return exe
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidate = Path(local) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


def installed_models(ollama: httpx.Client) -> list[str] | None:
    """List of model names, or None if Ollama is not running."""
    try:
        data = ollama.get("/api/tags", timeout=5.0).raise_for_status().json()
    except (httpx.HTTPError, ValueError):
        return None
    return [m.get("name", "") for m in data.get("models", [])]


def ensure_ollama_running(ollama: httpx.Client) -> list[str]:
    models = installed_models(ollama)
    if models is not None:
        return models
    exe = find_ollama()
    if not exe:
        webbrowser.open(OLLAMA_DOWNLOAD)
        raise Stop(
            f"Ollama is not installed. Install it from {OLLAMA_DOWNLOAD}\n"
            "Then double-click START_EVALAI.bat again."
        )
    say("      Starting Ollama...")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(
        [exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags
    )
    for _ in range(30):
        time.sleep(1)
        models = installed_models(ollama)
        if models is not None:
            return models
    raise Stop("Ollama did not start. Open the Ollama app from the Start menu, then try again.")


def ensure_model(ollama: httpx.Client, model: str, installed: list[str]) -> None:
    wanted = model if ":" in model else f"{model}:latest"
    if wanted in installed:
        say(f"      Model {model} is ready.")
        return
    say(f"      Downloading {model} (first time only, can take many minutes)...")
    last = ""
    with ollama.stream("POST", "/api/pull", json={"model": model}, timeout=600.0) as reply:
        reply.raise_for_status()
        for line in reply.iter_lines():
            if not line.strip():
                continue
            info = json.loads(line)
            if info.get("error"):
                raise Stop(f"Could not download {model}: {info['error']}")
            text = info.get("status", "")
            if info.get("total"):
                text = f"downloading {int(100 * info.get('completed', 0) / info['total'])}%"
            if text != last:
                print(f"\r      {text:<50}", end="", flush=True)
                last = text
    say("\n      Download complete.")


def warm_up(ollama: httpx.Client, model: str) -> None:
    """Load the model into memory first, so loading time is not counted as speed."""
    say("      Loading the model into memory...")
    reply = ollama.post(
        "/api/generate",
        json={"model": model, "prompt": "Say OK.", "stream": False, "options": {"num_predict": 5}},
        timeout=600.0,
    )
    if reply.status_code != 200:
        raise Stop(f"Ollama could not load {model}: {reply.text[:300]}")


# ------------------------------------------------------------------- the test

def run_test(app: httpx.Client, connection_id: str, poll: float = 1.0) -> dict:
    reply = app.post(
        "/api/runs",
        json={
            "suite_id": SUITE_ID,
            "connection_ids": [connection_id],
            "repetitions": 1,
            "concurrency": 1,
            "timeout_seconds": 120,
            "max_tokens": 256,
        },
    )
    if reply.status_code != 201:
        raise Stop(f"EvalAI could not start the test: {reply.json().get('error', reply.text)}")
    run_id = reply.json()["runs"][0]["id"]
    while True:
        data = app.get(f"/api/runs/{run_id}").raise_for_status().json()
        print(
            f"\r      Question {data['progress_done']} of {data['progress_total']} done",
            end="",
            flush=True,
        )
        if data["status"] not in ("queued", "running"):
            say()
            return data
        time.sleep(poll)


def report(data: dict) -> str:
    """Plain text result of a finished run."""
    cats = data.get("summary", {}).get("categories", {})
    perf = cats.get("performance", {})
    if data["status"] != "completed" or not perf.get("p50_ms"):
        errors = [r.get("error_message") for r in data.get("results", []) if r.get("error_message")]
        reason = data.get("error_message") or (errors[0] if errors else "No answers were received.")
        return f"The test did not finish properly.\nReason: {reason}"

    def seconds(ms: float) -> str:
        return f"{ms / 1000:.2f} seconds"

    lines = [
        f"  RESULT for {data['model_name']}",
        "",
        f"  Typical answer time (median) : {seconds(perf['p50_ms'])}",
        f"  Slow answers (p95)           : {seconds(perf['p95_ms'])}",
    ]
    if perf.get("mean_tokens_per_sec"):
        lines.append(f"  Writing speed                : {perf['mean_tokens_per_sec']:g} tokens per second")
    lines.append(f"  Timeouts / errors            : {perf['timeout_count']} / {perf['error_count']}")
    lines.append("")
    for key in ("performance", "accuracy", "safety", "reliability"):
        score = cats.get(key, {}).get("score")
        shown = "Not evaluated" if score is None else f"{score:g} / 100"
        lines.append(f"  {key.capitalize() + ' score':<29}: {shown}")
    return "\n".join(lines)


def main() -> int:
    server_thread = None
    try:
        say("[1/3] Starting EvalAI...")
        url, server_thread = start_server()
        with client(url) as app:
            conn = ollama_connection(app)
            say("[2/3] Checking Ollama...")
            with client(conn["base_url"] or "http://127.0.0.1:11434") as ollama:
                models = ensure_ollama_running(ollama)
                ensure_model(ollama, conn["model_name"], models)
                warm_up(ollama, conn["model_name"])
            say("[3/3] Testing your model (please wait, do not close this window)...")
            data = run_test(app, conn["id"])
        say()
        say("=" * 60)
        say(report(data))
        say("=" * 60)
        say(f"\nFull details: {url}  ->  open the latest run")
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
    except Stop as problem:
        say(f"\n{problem}")
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        say(f"\nSomething went wrong: {type(exc).__name__}: {exc}")
        return 1

    if server_thread:
        say("Keep this window open while you use the app. Close it when you are done.")
        try:
            while server_thread.is_alive():
                server_thread.join(1.0)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
