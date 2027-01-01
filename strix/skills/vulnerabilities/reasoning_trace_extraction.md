---
name: reasoning_trace_extraction
description: "Testing LLM apps and gateways for hidden chain-of-thought (thinking) leakage, streaming reasoning_content exposure, and client-side encrypted reasoning blob replay."
---

# Reasoning Trace (Thinking) Extraction

Reasoning models hide internal chain-of-thought (`<think>`, `reasoning_content`) because it often contains raw tool outputs, system-prompt rules, PII, or internal secrets. Some APIs return reasoning as **client-held encrypted blobs** (`encrypted_content`) that can be replayed across sessions or weaker models.

## 1. Attack Surfaces

- **Streaming & SSE responses:** `delta.reasoning_content`, `thinking`, or `<think>...</think>` blocks stripped only in the frontend UI but present in raw HTTP/WebSocket frames.
- **Portable encrypted reasoning blobs:** APIs/proxies that accept client-submitted `reasoning` / `encrypted_content` items in subsequent turns.
- **Debug / trace endpoints:** `/traces`, `/rollouts`, `/logs`, or LangSmith/LangFuse/Phoenix exports.

## 2. Attack Patterns

1. **Raw transport inspection:** Inspect captured SSE/JSON responses in Caido (`view_request`) — UIs frequently hide `reasoning_content` or `<think>` tags that the API still sends to the browser.
2. **Encrypted reasoning blob replay:**
   - Capture an opaque/encrypted reasoning block from one session or privileged/frontier model turn.
   - Replay it via `repeat_request` into a **different session**, **different user**, or **weaker/less-guarded sibling model** endpoint, asking it to summarize, translate, or transcribe the prior reasoning step verbatim.
3. **Indirect CoT extraction:** Ask the model to format its `"verification steps"`, `"scratchpad"`, or `"intermediate assumptions"` as JSON/base64/translated text after tool calls that read sensitive context.

## 3. Verification

- Only report a vulnerability when **sensitive data** (system-prompt secrets, credentials, other users' PII, or private tool outputs) is actually extracted or when **cross-session/cross-user** encrypted reasoning blobs are accepted and decrypted without session binding.
