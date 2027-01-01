# PadBridge developer commands. Run `make help` for a summary.
#
# The host needs PyGObject/GStreamer from Ubuntu packages, so the venv is
# built from the system interpreter with --system-site-packages.

SYSTEM_PYTHON ?= /usr/bin/python3
VENV          ?= .venv
PY            := $(VENV)/bin/python
PYTHON_PATHS  := host tests tools
ANDROID_DIR   := android
ANDROID_HOME  ?= $(HOME)/Android/Sdk
export ANDROID_HOME
ANDROID_JDK    = $(shell tools/find-jdk.sh)
GRADLE         = cd $(ANDROID_DIR) && JAVA_HOME="$(ANDROID_JDK)" ./gradlew --quiet

.DEFAULT_GOAL := help

.PHONY: install
install: venv ## Install the launcher and start PadBridge at login
	$(PY) -m padbridge desktop install
	$(PY) -m padbridge service install

.PHONY: help venv fmt fmt-check lint test smoke doctor display-server android-test android-build android-install android-debug linkprobe check clean

help: ## Show available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

# Prefer uv (no python3-venv package needed); fall back to stdlib venv + pip.
UV := $(shell command -v uv 2>/dev/null)

$(VENV)/.stamp: requirements-dev.txt host/pyproject.toml
ifdef UV
	$(UV) venv --quiet --allow-existing --system-site-packages --python $(SYSTEM_PYTHON) $(VENV)
	$(UV) pip install --quiet --python $(PY) -r requirements-dev.txt -e host
else
	$(SYSTEM_PYTHON) -m venv --system-site-packages $(VENV)
	$(PY) -m pip install --quiet -r requirements-dev.txt -e host
endif
	@touch $@

venv: $(VENV)/.stamp ## Create the dev virtualenv with the host installed editable

fmt: venv ## Format Python sources
	$(PY) -m ruff format $(PYTHON_PATHS)
	$(PY) -m ruff check --fix $(PYTHON_PATHS)

fmt-check: venv ## Check formatting without changing files
	$(PY) -m ruff format --check $(PYTHON_PATHS)

lint: venv ## Lint Python sources
	$(PY) -m ruff check $(PYTHON_PATHS)

test: venv ## Run host unit tests (excludes smoke tests)
	$(PY) -m pytest -m "not smoke"

smoke: venv ## Run smoke tests (repo layout, Python runtime, GStreamer)
	$(PY) -m pytest -m smoke

display-server: venv ## Download scrcpy's server for the second screen (checksum-verified)
	$(PY) -m padbridge fetch-display-server

doctor: venv ## Report host prerequisites (ADB, GStreamer elements, VA-API)
	$(PY) tools/doctor.py

android-test: ## Run Android JVM unit tests, or skip if the client is not scaffolded
	@if [ -x $(ANDROID_DIR)/gradlew ]; then \
		$(GRADLE) testDebugUnitTest; \
	else \
		echo "android-test: skipped ($(ANDROID_DIR)/gradlew not present)"; \
	fi

android-build: ## Build the Android app
	$(GRADLE) assembleOptimised
	@ls $(ANDROID_DIR)/app/build/outputs/apk/optimised/*.apk

# Compiling is optional: Android would do it some night later, and pages open slowly until then.
android-install: android-build ## Install the Android app on the connected device
	adb -d install -r $(ANDROID_DIR)/app/build/outputs/apk/optimised/app-optimised.apk
	-adb -d shell cmd package compile -m speed -f local.padbridge.client.debug

android-debug: ## Build the debug APK: quicker to build, slower to use
	$(GRADLE) assembleDebug
	@ls $(ANDROID_DIR)/app/build/outputs/apk/debug/*.apk

# Development only: PadBridge itself never needs Blood. BLOOD_CC defaults to the newest NDK's clang.
linkprobe: ## Test and build the Wi-Fi link probe for the PC and Android (needs Blood and the NDK)
	@cc="$${BLOOD_CC:-$$(ls -d $(ANDROID_HOME)/ndk/*/toolchains/llvm/prebuilt/linux-x86_64/bin/clang | sort -V | tail -1)}"; \
	export BLOOD_CC="$$cc"; mkdir -p tools/linkprobe/build && cd tools/linkprobe && \
	blood test && blood lint && \
	blood build linkprobe.main --release -o build/linkprobe && \
	blood build linkprobe.main --release --target android-arm64 -o build/linkprobe-android

check: fmt-check lint test smoke android-test ## Run everything required before a commit
	git diff --check

clean: ## Remove the virtualenv and caches
	rm -rf $(VENV) .pytest_cache .ruff_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
