# CivicPulse — Backend API (V10)

The independent Python/FastAPI backend for CivicPulse. The separate **civicpulse-frontend** React repository consumes this API over HTTP. The backend never needs frontend source, npm, or a browser to run.

> Hackathon prototype. It uses fictional demo accounts, municipal jurisdictions and simulated payments/vehicle tracking. Not for public production use.

## Start locally (Windows PowerShell, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Optional: populate fictional sample complaints via real agents:
.venv\Scripts\python.exe scripts/seed_demo.py
.venv\Scripts\python.exe -m uvicorn civicpulse.api:app --host 127.0.0.1 --port 8000
```

Linux/macOS: use `python3.12 -m venv .venv`, `.venv/bin/python`, and `cp .env.example .env`.

- API: http://127.0.0.1:8000
- Health: http://127.0.0.1:8000/health
- Interactive API documentation: http://127.0.0.1:8000/docs
- The website is served separately at http://127.0.0.1:5173.

## Connect the frontend

The backend allows exact origins `http://127.0.0.1:5173` and `http://localhost:5173` by default. Set `CIVICPULSE_ALLOWED_ORIGINS` in the backend's private `.env` to a comma-separated list of any additional/replacement authorized frontend origins; restart the API. Do not use a wildcard. The React frontend's public `CIVICPULSE_API_BASE` must point to the backend origin, without a path. Use matching HTTPS origins if deploying to a secure hosting environment.

Cross-origin API requests use JSON and an `X-Demo-Token` header. Allowed origins are a browser policy, not authentication; the existing fictional tokens/PIN are still demo credentials. Store secrets only in this repository's **untracked** local `.env` file or deployment environment. This service loads `.env` at API startup; pre-existing environment variables take precedence.

## Groq

Both LLM roles are configured server-side. In `.env`:

```dotenv
CIVICPULSE_LLM_MODE=groq
GROQ_INTENT_API_KEY=
GROQ_EVALUATOR_API_KEY=
GROQ_MODEL=qwen/qwen3.8-27b
PAYMENT_MODE=simulation
```

Set the two role keys locally in `.env`; `GROQ_API_KEY` is supported as a shared fallback. The backend uses Groq's asynchronous SDK with streamed, multimodal chat completions and validates the completed JSON against local schemas. Choose a vision-capable model ID actually available in your Groq account. Optional per-role model overrides are documented in `.env.example`. The default offline mode requires no key. The included provider tests mock network calls; live Groq access must be verified separately. The evaluator runs after the proposed action and uses a sealed blind assessment followed by validation. Neither model can directly commit complaints.

## Repository structure

```text
civicpulse/         FastAPI, agent orchestrator, MCP server/tools, policies, DB, tracking
config/             Domain registry, demo jurisdiction and urgency rules
dataset/            Prepared data, sources and validation utilities
models/             Local trained model artifact
prompts/            Intake, independent evaluation, audit prompts
scripts/            Seed and benchmark tools
tests/              Backend, API and agent tests
outputs/            Synthetic test/benchmark results
docs/               Detailed architecture and API examples
train.py            Local classifier training
.env.example        Safe configuration template
requirements.txt    Pinned Python dependencies
```

The default local SQLite database and uploaded evidence are created under `runtime/` (excluded from Git). Do not commit actual complaints, photos, user coordinates, API keys, virtual environments or databases. The included datasets and seed examples are demonstration data. See [architecture and technical notes](docs/ARCHITECTURE.md).

## Tests

```powershell
.venv\Scripts\python.exe tests/test_split_api.py
.venv\Scripts\python.exe tests/test_end_to_end.py
.venv\Scripts\python.exe tests/test_context_keywords.py
.venv\Scripts\python.exe tests/test_llm_and_safety.py
.venv\Scripts\python.exe tests/test_dashboard_workflows.py
.venv\Scripts\python.exe tests/test_photo_location.py
.venv\Scripts\python.exe tests/test_tracking_authorities.py
```

V10 verification: 9 API-separation/CORS checks and 52 tracking/authority regression checks passed. Other backend result files are retained from V9 and are historical; core policy and agent code are unchanged. The separate frontend's connected Chromium test passed 12 checks end to end using this API on a different origin. Tests use synthetic records and temporary databases. Core agent/model/skill files are preserved from V9. The separate frontend repo contains the browser tests; this repo does not serve `/app` or `/assets`.

## GitHub

Create a separate empty repository named `civicpulse-backend`, then from this folder:

```bash
git init
git add .
git commit -m "Initial CivicPulse backend"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/civicpulse-backend.git
git push -u origin main
```

Keep `.env` and `runtime/` private. This code is local-demo only: real municipal routing, secure accounts, verified payments, and authorized field GPS integration are not configured.
