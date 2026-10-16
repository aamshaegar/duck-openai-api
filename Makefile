.PHONY: all run test clean

all: test

run:
	@./scripts/start.sh

test:
	@./scripts/test.sh

clean:
	rm -rf dist/ .pytest_cache/ htmlcov/
	find . -type d -name "__pycache__" -exec rm -rf {} +
