.PHONY: install test lint api web dashboard up ingest

install:
	pip install -e ".[all]"

test:
	pytest -q

lint:
	ruff check src tests

ingest:
	python -m vaultvector.flows.daily

api:
	uvicorn vaultvector.api.main:app --reload --port 8000

web:
	uvicorn vaultvector.web.main:app --reload --port 8000

dashboard:
	streamlit run src/vaultvector/dashboard/app.py

up:
	docker compose up -d
