BLOOD ?= blood
PYTHON ?= python3

.PHONY: all core test
all: core

core:
	mkdir -p bin
	cd core && $(BLOOD) build -o "$(CURDIR)/bin/bloodforge"

test: core
	cd core && $(BLOOD) test
	BLOODFORGE_CORE="$(CURDIR)/bin/bloodforge" $(PYTHON) -m unittest discover -s core/tests -v
