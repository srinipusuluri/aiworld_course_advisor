# AIVU Course Advisor

A RAG + context-graph chatbot for the [AI Virtual University](https://srinipusuluri.github.io/AIWorld/) portal. It asks a student about their background (or reads a pasted LinkedIn profile / résumé), then recommends the next courses, with links back to the portal and the free guides and books.

The portal is **never modified**: the advisor only reads its public data.

![Welcome screen](web/docs/welcome-light.png)
![Conversation with recommendation cards](web/docs/conversation-light.png)

## What it does

- **Conversational intake**: asks one or two questions at a time, using the portal's six backgrounds (developer, data, BA/PM, architect, consultant, student).
- **Profile from text or file**: paste LinkedIn About/Experience text or upload a résumé / LinkedIn "Save to PDF". LinkedIn is **never scraped**.
- **Grounded recommendations**: courses, order, hours and weeks come from the portal's own paths and bundles through a context graph, not from the LLM. The LLM only writes the explanation.
- **Link safety**: every URL in an answer must come from the knowledge base, otherwise it is removed. A templated answer replaces any reply that names a course that doesn't exist.
- **Memory**: sessions resume, and a returning student is recognised if they opted in. "Forget me" deletes everything.
- **Four portal themes** (light, dark, ocean, sunset) and an embeddable widget.

## Architecture

Open [docs/ARCHITECTURE.html](docs/ARCHITECTURE.html) for the diagrams. In short:

```
Browser (React + TypeScript)  ──SSE──>  FastAPI  ──>  LangGraph agent  ──>  LLM (Ollama / Bedrock)
                                                         │
                                         advisor_core: graph + retrieval (deterministic)
                                                         │
                         data/build: Chroma vectors + graph.json   <──  kb-builder (reads the portal)
```

| Folder | What |
|---|---|
| `kb-builder/` | Python. Reads the portal with Playwright, builds the catalog, vector index and context graph, then verifies them |
| `src/advisor_core/` | Graph operations (paths, prerequisites, gaps) and retrieval |
| `src/advisor_agent/` | LangGraph agent, memory, guards |
| `src/advisor_api/` | FastAPI service (SSE chat, upload, forget-me) |
| `web/` | React + Vite + TypeScript UI and widget |
| `tests/` | pytest (unit, plus `live` tests against a real model) |
| `docs/` | API contract, architecture diagrams |

## Quick start (local, free)

Prerequisites: [uv](https://docs.astral.sh/uv/), Node 20+, [Ollama](https://ollama.com).

```bash
# 1. local model
ollama pull qwen3:8b            # ~5 GB; chat and extraction

# 2. python deps + knowledge base (reads the live portal, ~1-2 min first time)
cp .env.example .env
make setup
make kb

# 3. run
make api                        # FastAPI on http://localhost:8000
make web-dev                    # UI on http://localhost:5173  (in a second terminal)
```

Open http://localhost:5173. Chat from the terminal instead with `make chat`.

### Tests

```bash
make test         # Python unit tests (no network, fake LLM)
make test-live    # 6 student personas against real Ollama
make web-test     # tsc, eslint, vitest, Playwright (mock API)
```

The tests that need the built knowledge base skip with a message until you run `make kb`.

### Configuration

All settings are environment variables; see [.env.example](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `ollama` or `bedrock` |
| `OLLAMA_MODEL` | `qwen3:8b` | local chat model |
| `BEDROCK_MODEL_ID` | – | Claude model id (when using Bedrock) |
| `ALLOWED_ORIGINS` | `http://localhost:5173` | CORS allow-list |
| `AIVU_RUNTIME_DIR` | `data/runtime` | SQLite memory location |
| `RATE_LIMIT_*`, `MAX_*` | see file | rate limits, caps, upload size |

API endpoints and the SSE event schema are in [docs/API.md](docs/API.md).

## Known limitations

- **Latency.** On qwen3:8b a turn takes about 5–20 s. The recommendation cards appear early (a `plan` event, a few seconds in), but the written explanation streams only after the whole answer has been checked.
- **Time estimates.** The portal's own "study hours" label (lessons × 6) contradicts its stated durations, so the advisor shows the portal's weeks, scaled by the student's weekly hours, and labels them rough.
- **No deep links.** The portal has no per-course URLs, so "Open in portal" goes to the home page with a breadcrumb ("Programs → Generative AI → Course 2"). The guides and books link directly. Deep links need about five lines of hash routing in the portal; the advisor already has a `mode: deep` switch in `kb-builder/links.yaml`.
- **Curated data.** The portal doesn't state program prerequisites, the MLOps role's details, or which program teaches which skill. These are hand-curated in `kb-builder/overrides.yaml`, and the agent labels them as advice, not portal rules.
- **Small-model prose.** The 8B model's wording can be clumsy. Facts come from the plan data.
- **Rate limits and caps** are in-memory and single-process.
- CI: a GitHub Actions workflow is provided as `docs/ci.yml.example`; copy it to `.github/workflows/ci.yml` (pushing workflow files needs the `workflow` token scope).
- The Bedrock path and everything under "Migrating to AWS" below are **not yet tested**.

## Migrating to AWS

This is a migration guide for a first deployment, not something already running. Each local piece has a direct AWS equivalent:

| Local | AWS |
|---|---|
| Vite dev server | **S3 + CloudFront** (static site) |
| uvicorn on :8000 | **App Runner** (simplest) or **ECS Fargate**, from an **ECR** image |
| Ollama `qwen3:8b` | **Amazon Bedrock**, a Claude model (`LLM_PROVIDER=bedrock`) |
| SQLite memory | **DynamoDB** (checkpoints and profiles) |
| `data/build` (Chroma, graph) | baked into the container image at build time |
| `.env` | **Secrets Manager** / service environment variables |
| in-memory rate limit | **AWS WAF** rate rule, plus a shared store if you run more than one instance |

Why Bedrock and not a GPU box: an always-on GPU instance for an 8B model costs several hundred dollars a month. For a student chatbot, pay-per-token Claude is far cheaper. Embeddings stay on CPU inside the container, so they cost nothing.

### What still has to be built

These are the code gaps. Do them locally first, so they can be tested:

1. **Dockerfile** for the API: Python 3.13, `uv sync --extra bedrock --frozen`, then run `make kb` at build time (needs network and Chromium) or copy a pre-built `data/build/`. Download the bge-small model during the build so the container does not fetch it at start-up.
2. **DynamoDB memory.** The agent talks to memory through an interface (`src/advisor_agent/memory.py`). Add a DynamoDB implementation: one table for LangGraph checkpoints, one for student profiles (partition key `student_id`, TTL attribute for auto-expiry). Check the current `langgraph-checkpoint-aws` package, or write a small checkpointer, and keep the "forget me" delete complete.
3. **Bedrock test.** Set `LLM_PROVIDER=bedrock`, run `make test-live` and the six personas, and compare quality with Ollama before launch. Streaming and the structured-output calls need checking.
4. **CORS header.** Add `expose_headers=["Retry-After"]` to the API's CORS middleware so the UI can show the real wait time.
5. **Shared rate limiting** if you run more than one instance.

### Steps

Pick a region (Bedrock model access is region-specific) and replace the placeholders.

```bash
export AWS_REGION=us-east-1
export ACCOUNT=<your-account-id>
export REPO=aivu-advisor-api
```

**1. Enable the model.** In the Bedrock console → Model access, request access to a Claude model, then copy its model id into `BEDROCK_MODEL_ID`.

**2. Create the memory tables.**

```bash
aws dynamodb create-table --table-name aivu-checkpoints \
  --attribute-definitions AttributeName=pk,AttributeType=S AttributeName=sk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH AttributeName=sk,KeyType=RANGE \
  --billing-mode PAY_PER_REQUEST
aws dynamodb create-table --table-name aivu-profiles \
  --attribute-definitions AttributeName=student_id,AttributeType=S \
  --key-schema AttributeName=student_id,KeyType=HASH --billing-mode PAY_PER_REQUEST
aws dynamodb update-time-to-live --table-name aivu-profiles \
  --time-to-live-specification Enabled=true,AttributeName=expires_at
```

(Key names must match your DynamoDB memory implementation from step 2 above.)

**3. Build and push the image.**

```bash
aws ecr create-repository --repository-name $REPO
aws ecr get-login-password | docker login --username AWS --password-stdin $ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com
docker build --platform linux/amd64 -t $REPO .
docker tag $REPO:latest $ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO:latest
docker push $ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com/$REPO:latest
```

**4. Run the API on App Runner.** Create an App Runner service from the ECR image: port 8000, 1 vCPU / 2 GB to start (the embedding model needs memory), health check path `/healthz`. Give its instance role permission for `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on your model, and read/write on the two DynamoDB tables. Set the environment variables: `LLM_PROVIDER=bedrock`, `BEDROCK_MODEL_ID`, `AWS_REGION`, and `ALLOWED_ORIGINS=https://<your-cloudfront-domain>`.

**5. Host the UI.**

```bash
cd web && VITE_API_BASE=https://<your-api-domain> npm run build
aws s3 mb s3://<your-bucket>
aws s3 sync dist s3://<your-bucket> --delete
```

Put CloudFront in front of the bucket (use Origin Access Control, keep the bucket private). Better: add the API as a second CloudFront origin on `/api/*` so the browser sees one domain and CORS is not needed. Disable response buffering for the SSE route so tokens stream.

**6. Protect it.** Attach AWS WAF to CloudFront with a rate-based rule, add a budget alarm in AWS Budgets, and turn on CloudWatch alarms for 5xx rate and Bedrock throttling. Do not log message text.

**7. Rebuilding the knowledge base.** When the portal changes, run `make kb` locally or in CI, rebuild the image and redeploy. A GitHub Action on a monthly schedule is enough.

### Rough cost (low traffic)

| Item | Approx. per month |
|---|---|
| App Runner (1 vCPU / 2 GB, mostly idle) | $15–40 |
| CloudFront, S3, WAF | $5–15 |
| DynamoDB on-demand | under $1 |
| Bedrock tokens | a few cents per student conversation |

Estimates only. Check current AWS pricing before you commit.

A cheaper variant is a Lambda container with response streaming, which costs almost nothing when idle but has cold starts while the embedding model loads.

### Production checklist

- Auth or at least a bot challenge in front of `/chat` (the student UUID is the only capability today).
- A privacy notice and data-retention period that match your rules; profiles are stored only when the student opts in.
- Tracing (LangSmith / Langfuse) is **off** by default so no student data leaves your stack. Enable it only with consent.
- Run the evaluation personas against Bedrock before switching traffic.

###  Architecture

<img width="790" height="1522" alt="image" src="https://github.com/user-attachments/assets/3e97f734-5e23-4e01-b95e-1c0330068eb7" />

## Repository notes

Large or rebuildable files are not committed: `data/` (the built knowledge base), `.venv`, `node_modules`, build output and any downloaded models. Run `make setup kb` to recreate them.

## License

No license file has been added yet. Add one before accepting contributions.
