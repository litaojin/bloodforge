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

# Linux-only optional module. None of its inputs are required by core/test.
GLSLANG ?= glslangValidator
VULKAN_CPPFLAGS ?=
VULKAN_LIBS ?= -l:libvulkan.so.1
VULKAN_OUT ?= $(CURDIR)/bin
VULKAN_GEN = $(VULKAN_OUT)/vulkan-shaders
.PHONY: vulkan vulkan-module
vulkan: core vulkan-module

vulkan-module:
	mkdir -p "$(VULKAN_GEN)"
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_clay_vert -o "$(VULKAN_GEN)/clay_vert.h" core/native/shaders/clay.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_clay_frag -o "$(VULKAN_GEN)/clay_frag.h" core/native/shaders/clay.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_color_vert -o "$(VULKAN_GEN)/color_vert.h" core/native/shaders/color.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_color_frag -o "$(VULKAN_GEN)/color_frag.h" core/native/shaders/color.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_linear_depth_frag -o "$(VULKAN_GEN)/linear_depth_frag.h" core/native/shaders/linear_depth.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_object_ids_vert -o "$(VULKAN_GEN)/object_ids_vert.h" core/native/shaders/object_ids.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_object_ids_frag -o "$(VULKAN_GEN)/object_ids_frag.h" core/native/shaders/object_ids.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_camera_normals_vert -o "$(VULKAN_GEN)/camera_normals_vert.h" core/native/shaders/camera_normals.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_camera_normals_frag -o "$(VULKAN_GEN)/camera_normals_frag.h" core/native/shaders/camera_normals.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_vert -o "$(VULKAN_GEN)/lit_vert.h" core/native/shaders/lit.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_frag -o "$(VULKAN_GEN)/lit_frag.h" core/native/shaders/lit.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 -DPACKED_TEXTURES=1 --vn bf_lit_texture_vert -o "$(VULKAN_GEN)/lit_texture_vert.h" core/native/shaders/lit.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 -DPACKED_TEXTURES=1 --vn bf_lit_texture_frag -o "$(VULKAN_GEN)/lit_texture_frag.h" core/native/shaders/lit.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_shadow_vert -o "$(VULKAN_GEN)/lit_shadow_vert.h" core/native/shaders/lit_shadow.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_point_frag -o "$(VULKAN_GEN)/lit_point_frag.h" core/native/shaders/lit_point.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 -DPACKED_TEXTURES=1 --vn bf_lit_point_texture_frag -o "$(VULKAN_GEN)/lit_point_texture_frag.h" core/native/shaders/lit_point.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 -DMIXED_LIGHTS=1 --vn bf_lit_mixed_frag -o "$(VULKAN_GEN)/lit_mixed_frag.h" core/native/shaders/lit.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 -DMIXED_LIGHTS=1 -DPACKED_TEXTURES=1 --vn bf_lit_mixed_texture_frag -o "$(VULKAN_GEN)/lit_mixed_texture_frag.h" core/native/shaders/lit.frag
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_point_shadow_vert -o "$(VULKAN_GEN)/lit_point_shadow_vert.h" core/native/shaders/lit_point_shadow.vert
	LC_ALL=C $(GLSLANG) --target-env vulkan1.0 --vn bf_lit_point_shadow_frag -o "$(VULKAN_GEN)/lit_point_shadow_frag.h" core/native/shaders/lit_point_shadow.frag
	# Keep the module and its Vulkan loader dependency resident if a submission must be quarantined.
	$(CC) -std=c11 -O2 -Wall -Wextra -Werror -fPIC -fvisibility=hidden -shared $(VULKAN_CPPFLAGS) \
		-I"$(VULKAN_GEN)" core/native/preview_vulkan.c -Wl,-z,defs,-z,nodelete $(VULKAN_LIBS) -lm -o "$(VULKAN_OUT)/bloodforge-vulkan-v1.so.new"
	mv "$(VULKAN_OUT)/bloodforge-vulkan-v1.so.new" "$(VULKAN_OUT)/bloodforge-vulkan-v1.so"

# Independent optional finals module; do not couple it to the raster ABI.
.PHONY: vulkan-finals-module
vulkan-finals-module:
	mkdir -p "$(VULKAN_OUT)/vulkan-finals-shaders"
	LC_ALL=C $(GLSLANG) --target-env vulkan1.1 --vn bf_finals_comp -o "$(VULKAN_OUT)/vulkan-finals-shaders/finals_comp.h" core/native/shaders/finals.comp
	$(CC) -std=c11 -O2 -Wall -Wextra -Werror -fPIC -fvisibility=hidden -shared $(VULKAN_CPPFLAGS) \
		-I"$(VULKAN_OUT)/vulkan-finals-shaders" core/native/vulkan_finals.c -Wl,-z,defs $(VULKAN_LIBS) -o "$(VULKAN_OUT)/bloodforge-vulkan-finals-v1.so.new"
	mv "$(VULKAN_OUT)/bloodforge-vulkan-finals-v1.so.new" "$(VULKAN_OUT)/bloodforge-vulkan-finals-v1.so"

test: core
	cd core && $(BLOOD) test
	BLOODFORGE_CORE="$(CURDIR)/bin/bloodforge" $(PYTHON) -m unittest discover -s core/tests -v
