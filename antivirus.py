"""Scan one opaque temporary copy using the installed Windows antivirus."""

import os
import subprocess
import tempfile
from pathlib import Path


def defender(data):
    if os.name != "nt":
        raise OSError("Windows required")
    with tempfile.TemporaryDirectory(prefix="techvault-") as folder:
        path = Path(folder) / "document.bin"
        path.write_bytes(data)
        try:
            result = subprocess.run(
                [
                    r"C:\Program Files\Windows Defender\MpCmdRun.exe",
                    "-Scan",
                    "-ScanType",
                    "3",
                    "-File",
                    str(path),
                    "-DisableRemediation",
                ],
                capture_output=True,
                timeout=90,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired as exc:
            raise OSError("Scan timeout") from exc
        if result.returncode == 2:
            raise ValueError("Scan rejected")
        if (
            result.returncode
            or b"found no threats" not in result.stdout.lower()
            or not path.exists()
        ):
            raise OSError("No confirmed clean verdict")
