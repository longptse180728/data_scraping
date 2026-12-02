import os
from pathlib import Path

from dotenv import load_dotenv

MIGRATIONS = Path(__file__).resolve().parents[1] / "sql" / "migrations"


def apply_migrations(conn) -> list[str]:
    """Chạy các file .sql chưa áp dụng, theo thứ tự tên. Trả về danh sách file vừa chạy."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    applied = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            continue
        with conn.transaction():
            conn.execute(f.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (f.name,))
        applied.append(f.name)
    return applied


def main() -> None:
    from trinhsat.db import connect

    load_dotenv()
    conn = connect(os.environ["SUPABASE_DB_URL"])
    conn.execute("SET search_path TO public, extensions")
    for name in apply_migrations(conn):
        print("applied", name)
    print("done")


if __name__ == "__main__":
    main()
