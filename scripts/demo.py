"""Run the demo on this computer with an embedded PostgreSQL: python scripts/demo.py [port]

Needs the dev extras on Python 3.11 or 3.12, and the pages: cd frontend && npm ci && npm run build.
Everything is deleted when it stops.
Set DEEPSEEK_API_KEY (or OPENCODE_API_KEY, or ANTHROPIC_API_KEY for Claude) to ask questions.
"""

import os
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pgserver

EXAMPLE = Path(__file__).parent.parent / "examples" / "retail"
sys.path.insert(0, str(EXAMPLE))


def login(uri: str, user: str) -> str:
    parts = urlsplit(uri)
    return urlunsplit(parts._replace(netloc=f"{user}:@{parts.netloc.rpartition('@')[2]}"))


if __name__ == "__main__":
    import load

    port = sys.argv[1] if len(sys.argv) > 1 else "8000"
    with tempfile.TemporaryDirectory() as folder:
        server = pgserver.get_server(folder, cleanup_mode="stop")
        uri = server.get_uri()
        password = os.environ.setdefault("METRIGLOT_ADMIN_PASSWORD", secrets.token_urlsafe(12))
        os.environ["METRIGLOT_DSN"] = login(uri, "metriglot_all")
        os.environ["METRIGLOT_COMPARE_DSNS"] = login(uri, "metriglot_cn")
        os.environ["METRIGLOT_STORE_DSN"] = uri
        print(f"Open http://127.0.0.1:{port}  User: admin  Password: {password}", flush=True)
        try:
            sys.argv[1:] = [
                "serve",
                str(EXAMPLE / "model.yaml"),
                "--http",
                "--demo",
                "--port",
                port,
            ]
            load.main()
        finally:
            server.cleanup()
