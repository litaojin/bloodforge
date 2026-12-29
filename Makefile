BLOOD ?= blood
UV ?= uv
PYTHON ?= python3

.PHONY: all core stage-setup beauty-setup native-setup denoise-setup stage-test native-test test
all: core

core:
	mkdir -p bin
	cd core && $(BLOOD) build -o "$(CURDIR)/bin/bloodforge-core"

stage-setup:
	test -x .stage-venv/bin/python || $(UV) venv --python 3.12 .stage-venv
	$(UV) pip install --python .stage-venv/bin/python -r requirements-stage.txt

beauty-setup: stage-setup
	$(UV) pip install --python .stage-venv/bin/python -r requirements-beauty.txt

native-setup:
	test -x .native-venv/bin/python || $(UV) venv --python 3.13 .native-venv
	$(UV) pip install --python .native-venv/bin/python -r requirements-stage.txt -r requirements-beauty.txt -r requirements-native.txt

denoise-setup: beauty-setup native-setup
	$(UV) pip install --python .stage-venv/bin/python -r requirements-denoise.txt
	$(UV) pip install --python .native-venv/bin/python -r requirements-denoise.txt

stage-test: core
	.stage-venv/bin/python -E -m unittest discover -s tests -p 'test_stage_*.py' -v

native-test: core
	.native-venv/bin/python -E -m unittest discover -s tests -v

test: core
	cd core && $(BLOOD) test
	BLOODFORGE_CORE="$(CURDIR)/bin/bloodforge-core" $(PYTHON) -m unittest discover -s core/tests -v
	$(PYTHON) -m unittest discover -s tests -p 'test_cli.py' -v
