# Local AI configuration

Everything AI is **optional and local**. With no model and no extras TechVault still parses JDs (rules), extracts résumés (rules + logistic + layout
models), and ranks candidates (deterministic scoring + hash embeddings).

| Capability | Default | Optional upgrade | Env |
|---|---|---|---|
| JD understanding | rules | Ollama + `qwen2.5:1.5b` refines skills/competencies; output validated against a JSON schema and **grounded** (skills not present in the JD text are dropped) | `TV_LLM_PROVIDER`, `TV_LLM_URL`, `TV_LLM_MODEL`, `TV_LLM_FALLBACK_MODEL`, `TV_LLM_TIMEOUT` |
| Skill / title similarity | `hash-ngram-v1-256` (character n-gram vectors) | MiniLM-L6 (ONNX, `rag/`) — semantic matches ≥ 0.82 | `TV_EMBEDDER=auto\|minilm\|hash` |
| OCR | off (scanned files held as "needs OCR") | Tesseract CLI | `TV_OCR`, `TV_TESSERACT_PATH`, `TV_OCR_LANG` |

## Behaviour

* Provider abstraction: `ai_provider.llm()` returns an `OllamaProvider` or `None`. Calls use temperature 0, fixed seed, `format=<schema>`, output limit, one retry,
  then the fallback model; a dead server opens a 20 s circuit breaker so requests fail fast. Only loopback hosts are accepted unless `TV_LLM_ALLOW_REMOTE=1`.
* Health: `/v1/system/status` (admin) reports `ready`, `model_missing`, `unavailable`, `disabled` for the LLM, the active embedder id and OCR engine.
* Vectors are tagged with the embedder id; switching embedders triggers a re-index instead of mixing vector spaces.
* The job text is wrapped in `<jd>` tags and the system prompt tells the model to ignore instructions inside it.

## Installing the model (Windows dev machine, 8 GB RAM)

```
winget install Ollama.Ollama
ollama pull qwen2.5:1.5b        # ≈1 GB, CPU friendly (quantised)
set TV_LLM_PROVIDER=ollama
```

Docker: `docker compose --profile ai up -d` then `docker compose exec ollama ollama pull qwen2.5:1.5b`.

## Evaluation status (read this before trusting the model)

* **No Ollama or Tesseract was installed on the development machine**, so the LLM path was tested against a mock Ollama server (protocol, schema validation,
  fallback, circuit breaker, grounding, prompt-injection framing) and OCR against a stub engine (wiring only). **No Qwen accuracy or OCR accuracy was measured.**
* Model alternatives (Qwen 0.5B/1.5B/3B, Phi-3-mini, Llama 3.2 1B) were **not benchmarked** here; run `bench` them with your own JDs before changing `TV_LLM_MODEL`.
  The existing decision to keep the rule/logistic extractor as primary is unchanged: it is measured (see `docs/evaluation-extraction.json`), the LLM is not.
* MiniLM vs hash embedding was measured for speed only (10 000 profiles, `docs/benchmark-matching-*.json`).
