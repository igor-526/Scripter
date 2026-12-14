# =====VARIABLES=====
COMPOSE_DIR = .docker-compose
SERVICES_DIR = services
SERVICES_MANIFEST ?= services.manifest

# Docker compose files
COMPOSE_BE = $(COMPOSE_DIR)/docker-compose.backend.yml
COMPOSE_INFRA = $(COMPOSE_DIR)/docker-compose.infra.yml

# Docker compose commands (base, без -p — добавляется в таргетах)
DC_BE = docker compose -p scripter-backend -f $(COMPOSE_BE) --env-file $(SERVICES_DIR)/backend/.env
DC_INFRA = docker compose -p scripter-infra -f $(COMPOSE_INFRA) --env-file $(COMPOSE_DIR)/.env

.PHONY: build build-nc test lint format check check-backend \
		be-build be-build-nc be be-attach be-worker-restart \
		infra \


# =====BUILD COMMANDS=====
build: be-build

build-nc: be-build-nc

# =====INFRASTRUCTURE=====
infra:
	$(DC_INFRA) up -d

# =====MAIN BACKEND=====
be:
	$(DC_BE) up -d

be-attach:
	$(DC_BE) up

be-worker-restart:
	$(DC_BE) restart backend-worker

be-build:
	@echo "Building backend image..."
	$(DC_BE) build

be-build-nc:
	@echo "Building backend image without build cache..."
	$(DC_BE) build --no-cache

# =====CONTROLLED CORE RELEASE OPERATIONS=====
test:
	$(MAKE) -C $(SERVICES_DIR)/backend test

lint:
	$(MAKE) -C $(SERVICES_DIR)/backend lint

format:
	$(MAKE) -C $(SERVICES_DIR)/backend format

full-check: format lint test
