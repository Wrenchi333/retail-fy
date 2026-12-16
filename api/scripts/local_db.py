"""Run Postgres 16 without Docker, using the binaries bundled in the `pgserver` pip package.

    python scripts/local_db.py start    # init (first time), start on 127.0.0.1:5433, create databases
    python scripts/local_db.py stop
    python scripts/local_db.py status

Same port, user, password and database names as docker compose, so DATABASE_URL works for both
(use the pure-Python driver natively on Windows: postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy).
Data lives in retail-fy/.pgdata (git-ignored). For development only.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver

BIN = Path(pgserver.__file__).parent / "pginstall" / "bin"
DATA = Path(__file__).resolve().parents[2] / ".pgdata"
PORT = "5433"
LOG = DATA.parent / ".pgdata.log"


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    exe = BIN / (args[0] + (".exe" if sys.platform == "win32" else ""))
    return subprocess.run([str(exe), *args[1:]], check=check, capture_output=True, text=True)


def psql(sql: str) -> list:
    import pg8000.dbapi

    conn = pg8000.dbapi.connect(user="postgres", password="postgres", host="127.0.0.1", port=int(PORT))
    conn.autocommit = True
    try:
        cur = conn.cursor()
        cur.execute(sql)
        return cur.fetchall() if cur.description else []
    finally:
        conn.close()


def start() -> None:
    if not (DATA / "PG_VERSION").exists():
        with tempfile.NamedTemporaryFile("w", delete=False) as pw:
            pw.write("postgres")
        run("initdb", "-D", str(DATA), "-U", "postgres", "-A", "scram-sha-256", f"--pwfile={pw.name}", "-E", "UTF8")
        Path(pw.name).unlink()
        print(f"Initialised {DATA}")
    if run("pg_ctl", "status", "-D", str(DATA), check=False).returncode != 0:
        # No output capture: the server inherits pg_ctl's handles and would keep a pipe open forever.
        # Windows: give the server its own hidden console. DETACHED_PROCESS wasn't enough: pg_ctl starts postgres
        # via cmd.exe, which then opened a console of its own, and closing it (or Ctrl+C) killed the server.
        detach = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        subprocess.run(
            [str(BIN / "pg_ctl"), "start", "-D", str(DATA), "-l", str(LOG), "-w", "-o", f"-p {PORT} -h 127.0.0.1"],
            check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=detach,
        )
    if not psql("SELECT 1 FROM pg_roles WHERE rolname = 'retailfy'"):
        psql("CREATE ROLE retailfy LOGIN PASSWORD 'retailfy'")
    for db in ("retailfy", "retailfy_test", "retailfy_e2e"):
        if not psql(f"SELECT 1 FROM pg_database WHERE datname = '{db}'"):
            psql(f"CREATE DATABASE {db} OWNER retailfy")
    print(f"Postgres running on 127.0.0.1:{PORT} (databases retailfy, retailfy_test, retailfy_e2e)")


def stop() -> None:
    run("pg_ctl", "stop", "-D", str(DATA), "-m", "fast", check=False)
    print("Stopped")


def status() -> None:
    print(run("pg_ctl", "status", "-D", str(DATA), check=False).stdout.strip() or "not running")


if __name__ == "__main__":
    {"start": start, "stop": stop, "status": status}[sys.argv[1] if len(sys.argv) > 1 else "status"]()
