import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

bin_dir = Path.home() / "node_modules/@embedded-postgres/windows-x64/native/bin"
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)
    data = path / "db"
    pwd = secrets.token_hex(24)
    (path / "password").write_text(pwd + "\n")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def run(name, *args):
        subprocess.run(
            [bin_dir / (name + ".exe"), "-D", data, *args],
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    run(
        "initdb",
        "-U",
        "tester",
        "-A",
        "scram-sha-256",
        "--pwfile=" + str(path / "password"),
        "--locale=C",
        "-E",
        "UTF8",
    )
    run(
        "pg_ctl",
        "-l",
        str(path / "log"),
        "-o",
        f"-h 127.0.0.1 -p {port}",
        "-w",
        "start",
    )
    try:
        os.environ["TV_TEST_PG"] = (
            f"postgresql://tester:{pwd}@127.0.0.1:{port}/postgres"
        )
        subprocess.run(
            [sys.executable, "-m", "unittest", "-v", *sys.argv[1:]], check=True
        )
    finally:
        run("pg_ctl", "-m", "fast", "-w", "stop")
