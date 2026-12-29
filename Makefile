.PHONY: test demo serve docker-build docker-up lint
PYTHON ?= python3
export PYTHONPATH := src

test:
	$(PYTHON) -m unittest discover -s tests -v

demo:
	python3 scripts/demo.py

serve:
	$(PYTHON) -m terraform_aws_static_site serve

lint:
	$(PYTHON) -m compileall -q src tests scripts

docker-build:
	docker build -t terraform-aws-static-site .

docker-up:
	docker compose up --build
