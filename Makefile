COMPOSE ?= docker compose
ENV_FILE ?= $(if $(wildcard .env.compose),.env.compose,.env.compose.example)
DC = $(COMPOSE) --env-file $(ENV_FILE)
CONNECTED = $(DC) -f compose.yaml -f compose.system.yaml

.PHONY: up all connected shared-observability frontend backend build down down-connected ps logs config
up all:
	$(DC) up -d --build
connected:
	$(CONNECTED) up -d --build
shared-observability:
	$(CONNECTED) -f compose.shared-observability.yaml up -d --build
frontend backend:
	$(DC) up -d --build $@
build:
	$(DC) build
down:
	$(DC) down
down-connected:
	$(CONNECTED) down
ps:
	$(DC) ps
logs:
	$(DC) logs -f --tail=100 $(SERVICE)
config:
	$(DC) config --quiet
	$(CONNECTED) config --quiet
	$(CONNECTED) -f compose.shared-observability.yaml config --quiet

.PHONY: ci
ci:
	if [ -n "$$IAC_TEST_POSTGRES_URL" ]; then bash scripts/ci/test.sh; else bash scripts/ci/postgres.sh; fi
