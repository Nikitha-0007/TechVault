"""Local model access behind small interfaces: a JSON-producing LLM and a text embedder.

Cloud APIs are never required. Every call has a timeout, output is validated, and
failures degrade to deterministic code paths in the callers.
"""

import hashlib
import http.client
import json
import logging
import re
import threading
import time
import zlib
from array import array
from urllib.parse import urlparse

import config

log = logging.getLogger("techvault.ai")


class LLMUnavailable(Exception):
    pass


class LLMInvalid(Exception):
    pass


def validate(value, schema, path="$"):
    """Small JSON-schema subset check (type, enum, required, properties, items, min/max)."""
    t = schema.get("type")
    kinds = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if t in kinds:
        ok = isinstance(value, kinds[t]) and not (t in ("integer", "number") and isinstance(value, bool))
        if value is None and schema.get("nullable"):
            return
        if not ok:
            raise LLMInvalid(f"{path}: expected {t}")
    if "enum" in schema and value not in schema["enum"]:
        raise LLMInvalid(f"{path}: not in enum")
    if t == "object":
        for key in schema.get("required", []):
            if key not in value:
                raise LLMInvalid(f"{path}.{key}: missing")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                validate(value[key], sub, f"{path}.{key}")
    if t == "array":
        if len(value) > schema.get("maxItems", 10**6):
            raise LLMInvalid(f"{path}: too many items")
        for i, item in enumerate(value):
            if "items" in schema:
                validate(item, schema["items"], f"{path}[{i}]")


class OllamaProvider:
    name = "ollama"
    _down_until = 0.0
    _lock = threading.Lock()

    def __init__(self, url=None, model=None, fallback=None, timeout=None):
        cfg = config.llm()
        self.url = urlparse(url or cfg["url"])
        self.model = model or cfg["model"]
        self.fallback = cfg["fallback_model"] if fallback is None else fallback
        self.timeout = timeout or cfg["timeout"]
        if self.url.hostname not in ("127.0.0.1", "localhost", "::1") and not config.flag("TV_LLM_ALLOW_REMOTE"):
            raise LLMUnavailable("Remote model hosts require TV_LLM_ALLOW_REMOTE=1")

    def _request(self, method, path, body=None, timeout=None):
        conn = http.client.HTTPConnection(self.url.hostname, self.url.port or 80, timeout=timeout or self.timeout)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
            res = conn.getresponse()
            raw = res.read()
            if res.status != 200:
                raise LLMUnavailable(f"model server returned {res.status}")
            return json.loads(raw)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise LLMUnavailable(str(exc)[:200]) from exc
        finally:
            conn.close()

    def health(self):
        started = time.perf_counter()
        try:
            tags = self._request("GET", "/api/tags", timeout=3)
        except LLMUnavailable as exc:
            return dict(provider=self.name, status="unavailable", model=self.model, error=str(exc))
        names = [m.get("name", "") for m in tags.get("models", [])]
        present = any(n == self.model or n.split(":")[0] == self.model.split(":")[0] and ":" not in self.model for n in names)
        return dict(
            provider=self.name,
            status="ready" if present else "model_missing",
            model=self.model,
            installed=names[:20],
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    def generate_json(self, system, prompt, schema, num_predict=700):
        with self._lock:
            if time.time() < OllamaProvider._down_until:
                raise LLMUnavailable("model recently unavailable")
        last = None
        for model in [self.model] + ([self.fallback] if self.fallback else []):
            for _ in range(2):
                body = dict(
                    model=model, stream=False, format=schema, system=system, prompt=prompt, keep_alive="10m",
                    options=dict(temperature=0, seed=21, num_ctx=4096, num_predict=num_predict),
                )
                try:
                    data = self._request("POST", "/api/generate", body)
                except LLMUnavailable as exc:
                    last = exc
                    with self._lock:
                        OllamaProvider._down_until = time.time() + 20
                    break  # no point retrying a dead server; try fallback model
                try:
                    if data.get("done_reason") == "length":
                        raise LLMInvalid("response exceeded the output limit")
                    obj = json.loads(data["response"])
                    validate(obj, schema)
                    return obj
                except (ValueError, KeyError, LLMInvalid) as exc:
                    last = LLMInvalid(str(exc))
        raise last or LLMUnavailable("no model configured")


def llm():
    """The configured LLM provider, or None when disabled."""
    if config.llm()["provider"] in ("none", "off", ""):
        return None
    return OllamaProvider()


# ------------------------------------------------------------------ embeddings
def _norm(v):
    s = sum(x * x for x in v) ** 0.5
    return [x / s for x in v] if s else v


class HashEmbedder:
    """Deterministic feature-hashing embedder: word unigrams/bigrams plus character trigrams.

    It captures lexical overlap only (no true semantics). Used when MiniLM is unavailable.
    """

    id = "hash-ngram-v1-256"
    dim = 256

    def embed(self, texts):
        return [self._one(t) for t in texts]

    def _one(self, text):
        v = [0.0] * self.dim
        words = re.findall(r"[a-z0-9+#.]+", (text or "").lower())
        grams = [(w, 1.0) for w in words] + [(a + " " + b, 0.7) for a, b in zip(words, words[1:])]
        for w in words:
            padded = f"^{w}$"
            grams += [(padded[i:i + 3], 0.35) for i in range(len(padded) - 2)]
        for g, weight in grams:
            h = zlib.crc32(g.encode())
            v[h % self.dim] += weight if (h >> 16) & 1 else -weight
        return _norm(v)


class MiniLMEmbedder:
    """The repository's pinned local all-MiniLM-L6-v2 ONNX encoder (rag.embedding)."""

    id = "minilm-l6-v2"
    dim = 384

    def __init__(self):
        from rag import (
            embedding,  # raises ImportError when numpy/onnxruntime are absent
        )

        self._embed = embedding.embed
        embedding.encoder()  # verifies checksums and loads once

    def embed(self, texts):
        return [_norm([float(x) for x in row]) for row in self._embed(list(texts))]


_embedder = None
_embedder_lock = threading.Lock()


def embedder():
    """Process-wide embedder. 'auto' prefers MiniLM and falls back to the hash embedder."""
    global _embedder
    with _embedder_lock:
        if _embedder is None:
            choice = config.embedder_choice()
            if choice in ("auto", "minilm"):
                try:
                    _embedder = MiniLMEmbedder()
                except Exception as exc:
                    if choice == "minilm":
                        raise
                    log.info("MiniLM unavailable (%s); using hash embedder", type(exc).__name__)
            if _embedder is None:
                _embedder = HashEmbedder()
        return _embedder


def reset_embedder():
    global _embedder
    with _embedder_lock:
        _embedder = None


# ------------------------------------------------------------------ vector helpers
def pack(vec):
    return array("f", vec).tobytes()


def unpack(blob):
    a = array("f")
    a.frombytes(blob)
    return a


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]
