.PHONY: install run api test lint format bench artifacts docker-up docker-down

PYTHON := .venv/bin/python
STREAMLIT := .venv/bin/streamlit
UVICORN := .venv/bin/uvicorn
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff

install:
	python3.12 -m venv .venv
	$(PYTHON) -m pip install -r requirements-dev.txt

run:
	$(STREAMLIT) run app.py --server.port=8501

api:
	$(UVICORN) src.api.main:app --host 127.0.0.1 --port 8000 --reload

test:
	$(PYTEST) --cov=src --cov-report=term-missing

lint:
	$(RUFF) check src tests pages app.py

format:
	$(RUFF) format src tests pages app.py

bench:
	$(PYTHON) benchmarks/run_benchmarks.py

artifacts:
	$(PYTHON) scripts/generate_artifacts.py

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down
