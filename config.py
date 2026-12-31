"""Environment-driven settings. Read lazily so tests and operators can change them without a restart."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def env(name, default=None):
    value = os.environ.get(name)
    return default if value in (None, "") else value


def flag(name, default=False):
    return str(env(name, "1" if default else "0")).lower() in ("1", "true", "yes", "on")


def data_dir():
    """Working files (master workbook, backups). Never defaults to a user data folder outside the project."""
    path = Path(env("TV_DATA_DIR", ROOT / "var")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def trusted_hosts():
    return [h.strip() for h in env("TV_TRUSTED_HOSTS", "127.0.0.1").split(",") if h.strip()]


def llm():
    return dict(
        provider=env("TV_LLM_PROVIDER", "ollama").lower(),
        url=env("TV_LLM_URL", "http://127.0.0.1:11434"),
        model=env("TV_LLM_MODEL", "qwen2.5:1.5b"),
        fallback_model=env("TV_LLM_FALLBACK_MODEL", ""),
        timeout=float(env("TV_LLM_TIMEOUT", "90")),
    )


def embedder_choice():
    return env("TV_EMBEDDER", "auto").lower()  # auto | minilm | hash


def ocr_engine():
    return env("TV_OCR", "auto").lower()  # auto | tesseract | off


def log_level():
    return env("TV_LOG_LEVEL", "INFO").upper()
