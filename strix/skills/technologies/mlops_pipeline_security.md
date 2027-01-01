---
name: mlops_pipeline_security
description: "MLOps platform and model-artifact security testing (MLflow, Ray, Gradio, Streamlit, Jupyter, ComfyUI): exposed job/artifact APIs, unsafe pickle/torch/Keras deserialization, and credential leaks."
---

# MLOps Pipeline & Model-Artifact Security

1. **Exposed MLOps planes:**
   - **MLflow (`5000`):** `/api/2.0/mlflow/experiments/search`, `/get-artifact?path=...` (path traversal, unauthenticated run/secret logging).
   - **Ray (`8265`):** `/api/jobs/`, `/api/version` (unauthenticated job submission = RCE).
   - **Gradio / Streamlit / Jupyter / ComfyUI:** `/config`, `/file=`, `/queue/join`, `/api/kernels`.
2. **Model-artifact deserialization (white-box / code review):**
   - Flag unsafe deserialization in `.pkl`, `.pickle`, `.pt`, `.pth`, `.joblib`, `torch.load(..., weights_only=False)`, `pickle.loads`, `yaml.load` without `SafeLoader`, or Keras `.h5` `Lambda` layers; prefer `safetensors` and `weights_only=True`.
3. **Registry & credential hygiene:**
   - Check model registries and training pipelines for unauthenticated model overwrites, public/writable dataset buckets, and leaked `HF_TOKEN`, `WANDB_API_KEY`, or `OPENAI_API_KEY` in notebooks, logs, or env vars.
