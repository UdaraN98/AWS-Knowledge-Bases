.DEFAULT_GOAL := help
.PHONY: help setup hooks ollama local-up local-deploy local-down local-status test test-postman test-integration lint

export CHAT_MODEL ?= qwen3.5:9b
export EMBED_MODEL ?= qwen3-embedding:0.6b

help: ## List the available commands
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

setup: hooks ollama ## Install Python packages, Git hooks and the local models
	uv sync
	ollama pull $(EMBED_MODEL)
	ollama pull $(CHAT_MODEL)

hooks: ## Turn on the Git hook that protects main and checks branch names
	git config core.hooksPath .githooks

ollama: ## Start Ollama on the Mac (Docker on macOS cannot use the GPU)
	@curl -sf -m 2 http://127.0.0.1:11434/api/version >/dev/null || { \
	  mkdir -p $$HOME/.ollama/logs; \
	  OLLAMA_HOST=127.0.0.1:11434 OLLAMA_CONTEXT_LENGTH=16384 nohup ollama serve > $$HOME/.ollama/logs/kb-serve.log 2>&1 & \
	  for i in $$(seq 30); do curl -sf -m 2 http://127.0.0.1:11434/api/version >/dev/null && exit 0; sleep 1; done; \
	  echo "Ollama did not start; see ~/.ollama/logs/kb-serve.log"; exit 1; }

local-up: ollama ## Start the local AWS stack
	docker compose up -d
	@for i in $$(seq 60); do curl -sf -m 2 http://localhost:4566/_floci/health >/dev/null && echo "Floci is ready" && exit 0; sleep 1; done; \
	  echo "Floci did not start; run 'docker compose logs floci'"; exit 1

local-deploy: ## Deploy the app to the local stack and write the Postman environment
	uv run python scripts/local_deploy.py

local-down: ## Stop the local AWS stack and drop its state
	docker compose down

local-status: ## Show what is running
	@.claude/hooks/stack_status.sh

test: ## Run the unit tests (fast, no containers)
	uv run pytest tests/unit -q

test-postman: ## Run the Postman collection against the deployed app (needs local-deploy and the chat model)
	npx --yes newman@6.2.3 run postman/local.postman_collection.json -e postman/local.postman_environment.json

test-integration: ## Run the integration tests on a temporary Floci stack (PYTEST_ARGS="-k name")
	uv run python scripts/integration.py -- $(PYTEST_ARGS)

lint: ## Check formatting and lint
	uv run ruff format --check .
	uv run ruff check .
