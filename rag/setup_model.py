"""Run with python -m rag.setup_model from the TechVault root."""

import hashlib
import tempfile
import urllib.request
from pathlib import Path

from .embedding import ROOT, SHA

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
BASE = (
    f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}"
)


def install() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, expected in SHA.items():
        target = ROOT / name
        if target.is_file():
            with target.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() == expected:
                    continue
        asset = "onnx/model.onnx" if name == "model.onnx" else name
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            path = Path(tmp) / name
            h = hashlib.sha256()
            with (
                urllib.request.urlopen(f"{BASE}/{asset}", timeout=60) as src,
                path.open("wb") as out,
            ):
                while block := src.read(1024 * 1024):
                    if out.tell() + len(block) > 100_000_000:
                        raise ValueError("Model download exceeded size limit")
                    h.update(block)
                    out.write(block)
            if h.hexdigest() != expected:
                raise ValueError("Model checksum mismatch")
            path.replace(target)


if __name__ == "__main__":
    install()
