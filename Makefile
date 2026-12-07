SHELL := /bin/zsh
.DEFAULT_GOAL := help

PYTHON313 ?= /opt/homebrew/bin/python3.13
VENV ?= .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
PROJECT_ROOT := $(CURDIR)
PROJECT_ENV := QUANTUM_ART_ROOT="$(PROJECT_ROOT)"
AER_ENV := KMP_DUPLICATE_LIB_OK=TRUE KMP_INIT_AT_FORK=FALSE OMP_NUM_THREADS=1
RUN_DIR ?=

.PHONY: help check-python venv install reinstall test compile init simulate run-hardware render mint-prep all clean

help: ## Show available targets and their purpose.
	@awk 'BEGIN {FS = ":.*## "}; /^[a-zA-Z0-9_.-]+:.*## / {printf "%-14s %s\n", $$1, $$2}' "$(lastword $(MAKEFILE_LIST))"

check-python: ## Verify that the configured interpreter is Python 3.13.
	@"$(PYTHON313)" --version
	@"$(PYTHON313)" --version | grep -q '^Python 3\.13\.' || { echo "Configured interpreter is not Python 3.13."; exit 1; }

venv: check-python ## Create the project-local virtual environment.
	"$(PYTHON313)" -m venv "$(VENV)"

install: venv ## Install requirements and the local package into the virtual environment.
	"$(PIP)" install -r requirements.txt
	"$(PIP)" install .

reinstall: ## Force reinstall the local package into the existing virtual environment.
	"$(PIP)" install --force-reinstall --no-deps .

test: reinstall ## Reinstall the local package, then run the non-network smoke and regression tests.
	$(PROJECT_ENV) PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" -m unittest discover

compile: ## Compile Python sources to verify syntax.
	$(PROJECT_ENV) PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" -m compileall src tests

init: ## Verify interpreter, package versions, and IBM Runtime account loading.
	$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli init

simulate: ## Create a simulation-only preview archive.
	$(PROJECT_ENV) $(AER_ENV) "$(PYTHON)" -m quantum_art.cli simulate

run-hardware: ## Execute exactly one real IBM hardware run.
	$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli run-hardware

render: ## Render a confirmed hardware run; optionally set RUN_DIR=runs/<run-id>.
	@if [[ -n "$(RUN_DIR)" ]]; then \
		$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli render "$(RUN_DIR)"; \
	else \
		$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli render; \
	fi

mint-prep: ## Prepare manual objkt mint metadata; optionally set RUN_DIR=runs/<run-id>.
	@if [[ -n "$(RUN_DIR)" ]]; then \
		$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli mint-prep "$(RUN_DIR)"; \
	else \
		$(PROJECT_ENV) "$(PYTHON)" -m quantum_art.cli mint-prep; \
	fi

all: ## Run simulate, one real hardware execution, render, and mint-prep.
	$(PROJECT_ENV) $(AER_ENV) "$(PYTHON)" -m quantum_art.cli all

clean: ## Remove local caches and build artifacts while preserving runs and exports.
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
	find . -name '*.py[co]' -type f -delete
	rm -rf build dist .pytest_cache .mypy_cache .ruff_cache .hypothesis src/*.egg-info
