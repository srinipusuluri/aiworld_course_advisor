.PHONY: setup kb test test-live chat extract normalize index graph verify api web infra web-dev web-build web-test
setup:
	uv sync
	uv run playwright install chromium
kb: ## full KB build: extract -> normalize -> index -> graph -> verify
	uv run python kb-builder/build.py
test:
	uv run pytest -q
extract:
	uv run python kb-builder/extract.py
normalize:
	uv run python kb-builder/normalize.py
index:
	uv run python kb-builder/embed_index.py
graph:
	uv run python kb-builder/graph.py
verify:
	uv run python kb-builder/verify.py
test-live: ## real Ollama (qwen3:8b), slow
	uv run pytest -q -m live -s
chat:
	uv run python -m advisor_agent.cli
api: ## FastAPI on :8000
	uv run uvicorn advisor_api.app:app --host 127.0.0.1 --port 8000 --no-proxy-headers
web infra:
	@echo "$@: not implemented yet (later phase)"
web-dev: ## Vite dev server on :5173 (proxies /api -> :8000)
	cd web && npm install && npm run dev
web-build: ## static site + widget.js in web/dist
	cd web && npm install && npm run build && npm run build:widget
web-test: ## tsc, eslint, vitest, Playwright e2e (against the mock API)
	cd web && npm install && npx playwright install chromium && npm run typecheck && npm run lint && npm test && npm run test:e2e
