# ticket867: Self-hosted CPU model inference (aws-cpu-inference)

PR: #867
Branch: feat/cpu-inference

## Problem / goal

A customer who runs their own model (not a managed endpoint) had no
deployable path. `aws-cpu-inference` was a planning candidate only: no
blueprint, a placeholder estimate of $180–480, no signal from the request that
selects it, and images capped at 400 MB, which is too small for a model
runtime and its weights.

## Current repo state

The container web service blueprint (ECS Express) runs one 0.25 vCPU task. The
image push read each layer fully into memory.

## Research / references used

- Fargate's supported sizes: 1 vCPU with 2–8 GB.
- The container blueprint's policy already accepts any valid Fargate size, and
  pricing reads the size from the plan.

## Work planned for the PR

- `aws-cpu-inference` is a container profile. Its service gets 1 vCPU and
  4 GB, or 8 GB when the selection asks for more memory, with no GPU. A
  limitation states this and the ten-minute load window.
- Intent: a request to self-host a model (self-host, "my/our own … model",
  open-source/open-weights model, ONNX, llama.cpp, Ollama, Hugging Face,
  sentence-transformers, CPU inference) sets `self_hosted_model` and
  `allow_managed_model: false`.
- Planner: CPU inference only for a self-hosted model, which also rules out
  static, serverless, managed app/container, managed AI and (unless asked
  for) VM profiles. The estimate is $50–150.
- Image push: each layer is streamed in 8 MiB parts, and its digest is checked
  before the upload is completed. The archive cap is 2 GiB.

## Acceptance criteria

- A self-hosted CPU model request selects `aws-cpu-inference` at ordinary
  budgets, compiles a 1 vCPU / 4–8 GB service, passes policy with review
  findings only, and prices COMPLETE above the web service.
- Ordinary APIs are unaffected.

## Acceptance status

Met locally.

## Tests / validation performed

- `pytest` (3179 passed). New tests cover sizing, policy and pricing of the
  resized plan, planner selection at $1000/$300/$200, ordinary AI APIs, VM
  precedence, GPU exclusion, prompt detection and streamed layer upload.
- `make lint` and `make openapi-check`.

## Evidence files produced

None.

## Boundaries

- CPU only; GPU inference is separate.

## Follow-up work

- Hosted CPU inference cycle.
