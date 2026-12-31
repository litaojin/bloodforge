BLOOD ?= blood
PYTHON ?= python3

.PHONY: all core test
all: core

core:
	mkdir -p bin
	cd core && $(BLOOD) build -o "$(CURDIR)/bin/bloodforge"

NVCC ?= nvcc
.PHONY: cuda
cuda: core
	$(NVCC) -std=c++17 -O3 -arch=sm_89 --fmad=false -Xcompiler=-fPIC -shared --cudart shared \
		core/native/finals.cu -lnvidia-ml -o bin/bloodforge-cuda-v1.so.new
	# Remove NVCC's per-process tmpxft filename before hashing the loaded module.
	strip --strip-unneeded bin/bloodforge-cuda-v1.so.new
	mv bin/bloodforge-cuda-v1.so.new bin/bloodforge-cuda-v1.so

test: core
	cd core && $(BLOOD) test
	BLOODFORGE_CORE="$(CURDIR)/bin/bloodforge" $(PYTHON) -m unittest discover -s core/tests -v
