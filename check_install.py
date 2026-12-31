"""Verify an extracted distribution using a fresh Windows runtime and offline wheels."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent
wheels = Path(sys.argv[1]).resolve(strict=True)
env = {
    k: v
    for k, v in os.environ.items()
    if not k.startswith(("TV_", "TECHVAULT_", "PYTHON", "VIRTUAL_ENV"))
}
env["PYTHONNOUSERSITE"] = "1"
with tempfile.TemporaryDirectory(prefix="techvault-install-") as folder:
    app = Path(folder)
    for f in root.iterdir():
        if f.is_file() and (
            f.suffix in {".py", ".ps1", ".html", ".js", ".css", ".sql"}
            or f.name in {"requirements.txt", "extractor.json"}
        ):
            shutil.copyfile(f, app / f.name)

    def run(*args):
        subprocess.run(args, cwd=app, env=env, check=True)

    run(sys.executable, "-m", "venv", ".venv")
    python = str(app / ".venv/Scripts/python.exe")
    run(
        python,
        "-m",
        "pip",
        "install",
        "--no-index",
        "--only-binary=:all:",
        "--find-links",
        str(wheels),
        "-r",
        "requirements.txt",
    )
    run(python, "-m", "pip", "check")
    run(
        shutil.which("pwsh") or "powershell.exe",
        "-NoProfile",
        "-File",
        str(app / "Laptop.ps1"),
        "-Check",
    )
    print("Fresh offline Windows install and disposable account smoke passed")
