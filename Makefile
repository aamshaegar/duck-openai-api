.PHONY: all run agent test clean

all: test

run:
	@./scripts/start.sh

agent:
	@AGENT_MODE=true ./scripts/start.sh

test:
	@./scripts/test.sh

clean:
	rm -rf dist/ .pytest_cache/ htmlcov/
	find . -type d -name "__pycache__" -exec rm -rf {} +
