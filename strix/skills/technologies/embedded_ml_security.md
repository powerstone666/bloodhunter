---
name: embedded_ml_security
description: "Security testing for non-LLM and embedded ML models (ONNX, TFLite, CoreML, PyTorch, scikit-learn, XGBoost, vision/fraud/moderation classifiers): model extraction, unsafe deserialization, evasion, and confidence-score leakage."
---

# Embedded & Non-LLM ML Model Security

Use this skill when an application embeds or serves **non-LLM machine learning models** (fraud/risk scoring, content moderation, spam filters, OCR/CAPTCHA solvers, face/biometric matching, or recommendation/classification APIs in `.onnx`, `.tflite`, `.mlmodel`, `.pt`, `.pkl`, `.joblib`, `.h5`).

## 1. Model Discovery & Extraction

- **Client / mobile / desktop bundles:** Search APKs/IPAs, Electron `.asar`, Docker layers, or web/WASM assets for `.onnx`, `.tflite`, `.mlmodel`, `.pt`, `.pth`, `.bin`, `.safetensors`, `.joblib`, `.pkl`, `.h5`, or `tfjs` (`model.json` + `group*-shard*.bin`) — pair with `rea` when unpacking binaries/bundles.
- **API model extraction:** Check if prediction endpoints return raw probabilities/logits (`{"score": 0.498, "confidence": ...}`) rather than coarse labels, enabling threshold probing and surrogate-model training.

## 2. Artifact & Deserialization Risks (White-Box)

- Flag unsafe deserialization in `.pkl`, `.pickle`, `.joblib`, `.pt`, `.pth` (`torch.load(..., weights_only=False)`), `yaml.load` without `SafeLoader`, or Keras `.h5` `Lambda` / custom-object layers.
- Check model-update / hot-reload endpoints or writable S3/artifact buckets where replacing a model file executes arbitrary code on the inference worker.

## 3. Evasion, Bypass & Preprocessing Differentials

- **Input-preprocessing mismatches:** Test image/audio/tabular normalization differences between security filters and the model (EXIF orientation, alpha channels, SVG/WebP/APNG frames, Unicode homoglyphs, whitespace/zero-width chars in text classifiers).
- **Threshold & feature-gaming:** For fraud, risk, or moderation APIs, test whether attacker-controlled features (user-agent, headers, order fields, small numeric perturbations) shift the score below the block threshold.
- **Resource / DoS amplification:** Test oversized tensors, malformed dimensions, or high-resolution images against `/predict` / `/infer` endpoints (bounded checks only).
