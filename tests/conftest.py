import os
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from metriglot.model import load

SHOP = Path(__file__).parent.parent / "examples" / "shop"
SCHEMAS = ("shop", "odd")


@pytest.fixture(scope="session")
def model():
    return load(SHOP / "model.yaml")


@pytest.fixture(scope="session")
def admin_dsn(tmp_path_factory):
    """METRIGLOT_TEST_DSN must be a disposable superuser database: demo schemas are recreated."""
    if dsn := os.environ.get("METRIGLOT_TEST_DSN"):
        yield dsn
        return
    pgserver = pytest.importorskip("pgserver")
    server = pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="delete")
    yield server.get_uri()
    server.cleanup()


@pytest.fixture(scope="session")
def dsn(admin_dsn):
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        for schema in SCHEMAS:
            conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        conn.execute("DROP ROLE IF EXISTS metriglot_cn, metriglot_all")
        conn.execute((SHOP / "seed.sql").read_text(encoding="utf-8"))

    def login(user: str) -> str:
        return make_conninfo(admin_dsn, user=user)

    return login
