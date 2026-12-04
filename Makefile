
lint:
	ruff check pyramid_marshmallow tests
	ruff format --check pyramid_marshmallow tests

lint-fix:
	ruff check --fix pyramid_marshmallow tests

format:
	ruff format pyramid_marshmallow tests

test: lint
	pytest tests

coverage:
	pytest tests --run-slow --cov --cov-report=term --cov-report=html

build:
	rm -r dist/ || true
	pip install -q build
	python -m build --sdist --wheel --outdir dist/

publish: build
	pip install -q twine
	python -m twine upload dist/*

.PHONY: lint test coverage build publish
