BUILD_DIR ?= /tmp/opencode/librw-oracle-build
PYTHON ?= python3

.PHONY: all build dump render oracle compare render-fixture update-fixtures parity parity-fast scene-parity scene-parity-determinism corpus clean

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

update-fixtures:
	$(PYTHON) run_parity.py --skip-build --skip-corpus --skip-scene --update-fixtures

parity:
	$(PYTHON) run_parity.py

parity-fast:
	$(PYTHON) run_parity.py --skip-build --skip-corpus

scene-parity:
	$(PYTHON) run_scene_parity.py

scene-parity-determinism:
	$(PYTHON) run_scene_parity.py --runs 2

corpus:
	$(PYTHON) run_corpus.py

clean:
	rm -rf "$(BUILD_DIR)"
