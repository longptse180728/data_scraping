import os
import uuid

import pytest
from dotenv import load_dotenv

load_dotenv()


@pytest.fixture
def pg():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL chưa được đặt trong .env")
    from trinhsat.db import connect
    from trinhsat.migrate import apply_migrations

    schema = "t_" + uuid.uuid4().hex[:10]
    conn = connect(dsn)
    conn.execute(f'CREATE SCHEMA "{schema}"')
    conn.execute(f'SET search_path TO "{schema}", public, extensions')
    apply_migrations(conn)
    try:
        yield conn
    finally:
        conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.close()
