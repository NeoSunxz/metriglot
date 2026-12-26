"""Run a Python program and start it again whenever src/ or examples/ change.

    python scripts/dev.py examples/retail/load.py serve examples/retail/model.yaml --http

compose.dev.yaml uses it. The pages in frontend/ are reloaded by Vite instead.
"""

import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
SKIPPED = {"__pycache__", "app"}  # app/ holds the compiled pages
RETRY = 15  # seconds until a program that failed is tried again, for example without a database


def files() -> dict[Path, int]:
    found = {}
    for folder in ("src", "examples"):
        for path in (ROOT / folder).rglob("*"):
            if SKIPPED.isdisjoint(path.relative_to(ROOT).parts):
                try:
                    if path.is_file():
                        found[path] = path.stat().st_mtime_ns
                except FileNotFoundError:
                    pass  # deleted just now
    return found


def stop(program: subprocess.Popen) -> None:
    program.terminate()
    try:
        program.wait(5)
    except subprocess.TimeoutExpired:  # an answer is still being written
        program.kill()
        program.wait()


def main() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    known = files()
    while True:
        program = subprocess.Popen([sys.executable, *sys.argv[1:]])
        failed = None
        try:
            while (now := files()) == known:
                if program.poll() is not None:
                    failed = failed or time.monotonic()
                    if time.monotonic() - failed > RETRY:
                        break
                time.sleep(1)
        finally:
            stop(program)
        # Switching branches changes many files: wait until that is over.
        while now != known:
            known = now
            time.sleep(0.5)
            now = files()
        print("Starting again.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
