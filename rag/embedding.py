"""Pinned local sentence-transformers/all-MiniLM-L6-v2, ONNX mean pooling."""

import hashlib
import re
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

MODEL = "all-MiniLM-L6-v2"
PIPELINE = 1
ROOT = Path(__file__).resolve().parents[1] / ".local" / "rag-minilm"
SHA = {
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
}
SECTIONS = {
    "header": "contact|contact details|personal details",
    "summary": "summary|professional summary|profile|career objective|objective|about me|career summary",
    "skills": "skills|technical skills|core competencies|key skills|technology stack|technologies|technical expertise|skills and tools",
    "experience": "experience|employment|professional experience|work experience|employment history|work history|career history|professional background",
    "projects": "projects|key projects|project experience|project details|personal projects",
    "education": "education|academic qualifications|educational qualifications|academics|academic background",
    "certifications": "certifications|certificates|licenses and certifications|professional certifications",
    "achievements": "achievements|awards|awards and achievements|accomplishments",
    "other": "languages|references|interests|hobbies|declaration|additional information",
}
HEADINGS = {h: k for k, aliases in SECTIONS.items() for h in aliases.split("|")}


@dataclass(frozen=True)
class Chunk:
    section: str
    content: str
    start: int
    end: int
    first_page: int | None
    last_page: int | None
    tokens: int


@lru_cache(maxsize=1)
def encoder():
    for name, digest in SHA.items():
        with (ROOT / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise RuntimeError("MiniLM asset checksum failed")
    tok = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = 4
    session = ort.InferenceSession(
        str(ROOT / "model.onnx"), settings, providers=["CPUExecutionProvider"]
    )
    return tok, session


def chunks(pages: list[str], pdf: bool) -> list[Chunk]:
    text = "\n".join(pages)
    starts = [0]
    for page in pages[:-1]:
        starts.append(starts[-1] + len(page) + 1)
    boundaries = [(0, "header")]
    for line in re.finditer(r"(?m)^[^\n]+", text):
        key = line[0].partition(":")[0].strip(" \t•-–—").casefold().replace("&", "and")
        section = HEADINGS.get(" ".join(key.split()))
        if section:
            boundaries.append((line.start(), section))
    boundaries.append((len(text), "other"))
    tok, _ = encoder()
    result = []
    for (base, section), (stop, _) in zip(boundaries, boundaries[1:]):
        offsets = tok.encode(text[base:stop], add_special_tokens=False).offsets
        i = 0
        while i < len(offsets):
            j = min(i + 220, len(offsets))
            if j < len(offsets):
                for k in range(j, i + 155, -1):
                    if "\n" in text[base + offsets[k - 1][1] : base + offsets[k][0]]:
                        j = k
                        break
            start = base + offsets[i][0]
            end = base + offsets[j - 1][1]
            body = text[start:end]
            count = len(tok.encode(body).ids)
            if not body.strip() or count > 256 or len(result) >= 512:
                raise ValueError("Invalid chunk or excessive document complexity")
            result.append(
                Chunk(
                    section,
                    body,
                    start,
                    end,
                    bisect_right(starts, start) if pdf else None,
                    bisect_right(starts, end - 1) if pdf else None,
                    count,
                )
            )
            if j == len(offsets):
                break
            i = j - 32
    if not result:
        raise ValueError("No indexable resume text")
    return result


def embed(texts: list[str]) -> np.ndarray:
    tok, session = encoder()
    vectors = []
    for i in range(0, len(texts), 16):
        ids = [tok.encode(t).ids for t in texts[i : i + 16]]
        width = max(map(len, ids))
        if width > 256:
            raise ValueError("Input exceeds MiniLM context")
        tokens = np.zeros((len(ids), width), dtype=np.int64)
        mask = np.zeros_like(tokens)
        for row, values in enumerate(ids):
            tokens[row, : len(values)] = values
            mask[row, : len(values)] = 1
        inputs = {
            "input_ids": tokens,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(tokens),
        }
        hidden = session.run(
            None, {x.name: inputs[x.name] for x in session.get_inputs()}
        )[0]
        if hidden.shape != (*tokens.shape, 384):
            raise ValueError("Unexpected encoder output")
        pooled = (hidden * mask[..., None]).sum(axis=1) / mask.sum(
            axis=1, keepdims=True
        )
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms <= 0).any():
            raise ValueError("Invalid embedding")
        vectors.append((pooled / norms).astype(np.float32))
    return np.concatenate(vectors) if vectors else np.empty((0, 384), dtype=np.float32)
