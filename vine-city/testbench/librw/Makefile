BUILD_DIR ?= /tmp/opencode/librw-oracle-build
PYTHON ?= python3

.PHONY: all build dump render oracle compare render-fixture clean

all: build

build:
	./build.sh all

dump:
	./build.sh dump

render:
	./build.sh render

compare:
	$(PYTHON) compare.py

oracle:
	$(PYTHON) run_oracle.py

render-fixture:
	$(PYTHON) run_oracle.py --skip-build --skip-vine --views front34

clean:
	rm -rf "$(BUILD_DIR)"
