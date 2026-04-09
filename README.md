# AI Performance Engineering 2026 - Repository Summarizer

FastAPI service that analyzes a public GitHub repository and returns structured JSON:

- `summary: string`
- `technologies: string[]`
- `structure: string`

Endpoint: `POST /summarize`

## What the service does

1. Validates a GitHub repository URL (`owner/repo` root only).
2. Fetches repository metadata and full tree from GitHub API.
3. Selects representative files with a core-first quota algorithm.
4. Downloads bounded file excerpts.
5. Builds an evidence-rich prompt.
6. Calls Nebius Token Factory via OpenAI-compatible SDK.
7. Validates and sanitizes output; falls back deterministically if needed.

## Step-by-step setup (clean machine)

Prerequisites:
- Python 3.11+
- Internet access
- Nebius API key

1. Open terminal and enter project:
```bash
cd /Users/guypeer/nebius-academy
```

2. Create and activate a virtual environment:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Edit `.env` and set at least:
```bash
NEBIUS_API_KEY=your_key_here
```

5. Run the API:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

6. Health check:
```bash
curl http://localhost:8000/healthz
```

7. Test `/summarize`:
```bash
curl -X POST http://localhost:8000/summarize \
  -H 'Content-Type: application/json' \
  -d '{"github_url":"https://github.com/tiangolo/fastapi"}'
```

## Model choice

Default model: `meta-llama/Llama-3.3-70B-Instruct-fast` through Nebius Token Factory. It provides strong instruction-following and stable JSON-like outputs with good latency for this workload.

## Repository content strategy

The pipeline is intentionally code-first.

Included first:
- Workspace manifests (`package.json`, `pyproject.toml`, `go.mod`, etc.)
- Core source files in architecture-heavy locations (`core/`, `main/`, `src/`, plus common secondary code dirs)
- Entrypoints and high-signal implementation files

Constrained aggressively:
- Docs/README files
- Tooling/lint/test config files
- Governance docs (`LICENSE`, `SECURITY`, `CODE_OF_CONDUCT`, etc.)

Skipped:
- Binaries/media/build artifacts
- Lock files
- Vendor/cache dirs (`node_modules`, `dist`, `build`, etc.)
- `*.test.*`, `*.spec.*`, `_test.*`, `-test.*`, `_spec.*`, `-spec.*`
- Oversized files (default `>200KB`)

Why: this keeps prompt budget focused on architecture/runtime behavior instead of policy/config noise.

## Core-first selection policy (current)

Given `N = max_selected_files` (default `50`):

- Reserve manifests early (up to 2 minimum if available).
- Reserve core source aggressively (`>= floor(0.60 * N)` target when available).
- Apply category caps for non-core classes:
  - docs/readme capped low
  - tooling config capped low
  - governance capped to minimal presence
- Apply diversity controls by top-level bucket, subtree, and extension.
- If strict caps underfill, relax diversity for core/manifest/other first.
- Only then relax docs/tooling/governance with hard ceilings, so they cannot dominate.

This produces deterministic, architecture-biased context with bounded fallback relaxation, and may intentionally return fewer than `N` files when only low-signal files remain.

## Technology inference policy

Technology labels use weighted evidence:
- Manifest marker: `+3`
- GitHub primary language: `+2`
- Selected source-file evidence: `+1` each (capped)

Rules:
- Keep labels with sufficient score only.
- Prefer runtime technologies.
- Non-core labels (e.g., `YAML`, `Docker`, `Terraform`) are suppressed when strong runtime technologies are present.
- Infra-only repositories can still return non-core technologies when runtime signals are weak.

## Design decisions

- Repository-root URLs only:
  - The service accepts only `https://github.com/<owner>/<repo>` style URLs. This removes ambiguity from issue/tree/blob links and keeps ingestion deterministic.
- Core-first file selection:
  - The selector prioritizes manifests and runtime source files (`src/`, `core/`, `main/`, `apps/`, `services/`) and caps docs/tooling/governance files so repository summaries stay architecture-focused.
- Bounded context:
  - File selection is capped (`max_selected_files`), large files are skipped, excerpts are truncated per file, and total prompt context is capped to avoid large-repository failures and runaway LLM cost.
- Deterministic guardrails after the model:
  - The model output is sanitized to keep the schema stable (`summary`, `technologies`, `structure`), remove weak/noisy technology labels, and ensure the final response stays concise.
- Fallback path:
  - If Nebius returns invalid output or is unavailable, the API still returns a meaningful deterministic summary built from repository metadata, selected paths, and inferred technologies.
- Public repos only:
  - Private or inaccessible repositories are rejected explicitly, matching the task constraints and keeping the GitHub access model simple.

## How this meets the scoring criteria

- Functionality:
  - The API returns the required `summary`, `technologies`, and `structure` fields, and a deterministic fallback keeps responses meaningful if the LLM fails.
- Repo processing:
  - File selection is core-first and skips low-value inputs such as binaries, lock files, oversized files, and test/spec noise.
- Context management:
  - The pipeline caps selected files, truncates per-file excerpts, enforces a total context budget, and stops snippet fetching early when the budget is exhausted.
- Prompt engineering:
  - The prompt is explicit about the repository evidence, required JSON schema, and output constraints.
- Code quality and error handling:
  - The code is split into API, GitHub ingestion, prompt building, sanitization, and fallback layers, with explicit handling for invalid URLs, private repos, upstream failures, and unexpected errors.
- Documentation:
  - This README includes setup, API contract, file-selection strategy, context-management approach, and the main design decisions.

## Tests and lint

```bash
ruff check .
pytest -q
```

## Docker

Build:
```bash
docker build -t nebius-repo-summarizer .
```

Run:
```bash
docker run --rm -p 8000:8000 --env-file .env nebius-repo-summarizer
```

## Error behavior

- `422`: request schema invalid
- `400`: unsupported/non-public/invalid GitHub repository input
- `502`: upstream GitHub or Nebius failure
- `500`: unexpected internal error

Error bodies returned by server exception handlers use:
```json
{"status":"error","message":"..."}
```
