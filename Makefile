.PHONY: all run test build clean

all: build

run:
	@./scripts/start.sh

test:
	@./scripts/test.sh

build:
	@./scripts/build-extension.sh

clean:
	rm -rf dist/ .pytest_cache/ htmlcov/
	find . -type d -name "__pycache__" -exec rm -rf {} +
