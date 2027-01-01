---
name: ai_gateway_serving
description: "AI gateway, LLM proxy, and model-serving security testing (LiteLLM, Ollama, vLLM, TGI, Triton): key/tenant isolation, multimodal SSRF, api_base overrides, and unauthenticated model actions."
---

# AI Gateway & Model-Serving Security Testing

1. **Fingerprint endpoints:** `/v1/models`, `/models`, `/v1/chat/completions`, `/v1/embeddings`, `/health`, `/metrics`, `/openapi.json`, `/docs`.
2. **Product-specific & local-hosted inference surfaces:**
   - **LiteLLM Proxy:** `/key/info`, `/user/info`, `/team/list`, `/config`, `/spend/logs` — test master-key vs. virtual-key authorization and SSRF via `api_base` overrides.
   - **Ollama (`11434`):** `/api/tags`, `/api/show`, `/api/ps`, `/api/pull`, `/api/create`, `/api/delete` — check unauthenticated model pull/SSRF, `Modelfile` template/system-prompt overrides, or deletion.
   - **llama.cpp / LM Studio (`1234`) / LocalAI (`8080`):** `/props`, `/slots`, `/v1/models`, `/models/apply` — check unauthenticated slot/KV-cache inspection, model loading from arbitrary paths/URLs, or local-only listener exposure.
   - **vLLM / TGI / Triton (`8000`):** `/v2/models`, `/v2/health/ready`, `/metrics`, `/tokenize`.
   - **Leaked Google `AIza...` Keys → Gemini API:** Never assume a client `AIza...` key from JS/mobile is Maps/Firebase-only—check `GET https://generativelanguage.googleapis.com/v1beta/models?key=<key>`, `/v1beta/files?key=<key>`, and `/v1beta/cachedContents?key=<key>` for exposed uploaded datasets, cached prompts, or unrestricted Gemini access.
3. **Gateway attacks:**
   - **Multimodal SSRF:** pass an `allocate_oob_probe` URL in `image_url`, `file_url`, or `audio_url` inside `/v1/chat/completions`.
   - **Cross-tenant isolation:** run `identity_diff` across two API keys (`user_a`, `user_b`) on `/v1/files`, `/v1/assistants`, `/v1/threads`, `/v1/batches`, and `/v1/fine_tuning/jobs`.
   - **Output sinks:** pair with `llm_prompt_injection` for system-prompt/secret extraction and Markdown/HTML XSS in UI rendering.
