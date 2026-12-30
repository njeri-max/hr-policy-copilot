UV := $(shell command -v uv || echo .venv/bin/uv)
BIN := .venv/bin

# No fixed release exists for these. All of them need Chroma's HTTP server, which this app never
# starts: it uses Chroma in-process, and only when the optional `semantic` extra is installed.
SERVER_ONLY := $(addprefix --ignore-vuln ,PYSEC-2026-311 PYSEC-2026-3813 PYSEC-2026-3814 \
	PYSEC-2026-3815 PYSEC-2026-4403 PYSEC-2026-4404 PYSEC-2026-4405 PYSEC-2026-4406)

.PHONY: setup setup-semantic run check lint types test eval audit demo docker

setup: ## Install everything and the git hooks
	$(UV) sync --inexact
	$(BIN)/pre-commit install

setup-semantic: ## Also install meaning-based search (about 400 MB)
	$(UV) sync --inexact --extra semantic

run: ## Start the app on http://127.0.0.1:8000
	$(BIN)/uvicorn --factory app.main:create_app --reload --reload-dir app --reload-dir data

check: ## Everything CI checks except the container
	$(MAKE) -j4 lint types test eval

lint:
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

types:
	$(BIN)/mypy

test:
	$(BIN)/pytest --cov

eval:
	$(BIN)/python -m evals.run -v

audit: ## Look for known vulnerabilities in the locked dependencies
	$(UV) export --frozen --no-emit-project -q -o .venv/audit.txt
	$(BIN)/pip-audit --disable-pip --require-hashes -r .venv/audit.txt
	$(UV) export --frozen --all-extras --no-emit-project -q -o .venv/audit-all.txt
	$(BIN)/pip-audit --disable-pip --require-hashes -r .venv/audit-all.txt $(SERVER_ONLY)

demo: ## Build the GitHub Pages demo and serve it on http://127.0.0.1:8001
	$(BIN)/python browser_demo/build.py
	$(BIN)/python -m http.server -d dist 8001 --bind 127.0.0.1

docker:
	docker build -t hr-policy-copilot .
