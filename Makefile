# Run from an activated virtual environment, or override: make test PYTHON=.venv/Scripts/python.exe
PYTHON ?= python

.PHONY: help install data eda features tune backtest agent-clean agent-faults agent-runs agent-eval figures readme test lint format

help:
	@echo "Targets: install data eda features tune backtest agent-eval figures test lint format"

install:
	$(PYTHON) -m pip install -r requirements.txt
	$(PYTHON) -m pip install -e . --no-deps

# Pipeline stages. Each one fails loudly until its module exists (§10 gates).
data:
	$(PYTHON) -m windfc.data

features:
	$(PYTHON) -m windfc.features

eda:
	$(PYTHON) -m windfc.eda

# Tuning uses the validation months only; its output is frozen by hand into configs/backtest.yaml.
tune:
	$(PYTHON) -m windfc.backtest tune

backtest:
	$(PYTHON) -m windfc.backtest run
	$(PYTHON) -m windfc.backtest run-observed

# Agent evaluation (§8). agent-clean and agent-runs call the Claude API (a few cents in total).
agent-clean:
	$(PYTHON) -m windfc.agent.clean_month

agent-faults:
	$(PYTHON) -m windfc.agent.faults

agent-runs:
	$(PYTHON) -m windfc.agent.loop --month 2026-01 --run-name run1 --table data/interim/faulted_eval_month.parquet
	$(PYTHON) -m windfc.agent.loop --month 2026-01 --run-name run2 --table data/interim/faulted_eval_month.parquet
	$(PYTHON) -m windfc.agent.loop --month 2026-01 --run-name run3 --table data/interim/faulted_eval_month.parquet

agent-eval:
	$(PYTHON) -m windfc.agent.score

figures:
	$(PYTHON) -m windfc.plots

# README numbers and tables come only from results/ (CLAUDE.md §3.6).
readme:
	$(PYTHON) -m windfc.report

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check src tests
	$(PYTHON) -m ruff format --check src tests

format:
	$(PYTHON) -m ruff check --fix src tests
	$(PYTHON) -m ruff format src tests
