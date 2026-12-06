.PHONY: seed test check verify

seed:
	python -m api.seed --cafe two-shots --open-orders 40

test:
	pytest

check:
	ruff check api tests tools scripts evals
	mypy api
	npm --prefix web run lint
	npm --prefix web run check:deps
	python tools/checks/check_feature_maps.py

verify:
	python scripts/verify.py
