.PHONY: test lint contract

test:
	pytest tests/ --ignore=tests/contract

lint:
	pre-commit run --all-files

contract:
	scripts/contract-tests.sh
