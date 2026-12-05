CXX ?= g++
CPPFLAGS := -Iinclude
CXXFLAGS ?= -std=c++20 -O2 -g -Wall -Wextra -Wpedantic -Werror -pthread
SOURCES := src/main.cpp src/collector.cpp src/producer.cpp src/sink.cpp

.PHONY: all test unit integration bench report clean sanitize tsan qa-bundle
all: build/prento
build:
	mkdir -p build
build/prento: $(SOURCES) $(wildcard include/prento/*.hpp) | build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(SOURCES) -o $@
build/core-test: tests/core_test.cpp $(wildcard include/prento/*.hpp) | build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $< -o $@
unit: build/core-test
	./build/core-test
integration: build/prento
	python3 -m unittest discover -s tests -p 'test_*.py' -v
test: unit integration
bench: build/prento
	python3 scripts/bench.py --output results/latest
report:
	python3 scripts/report.py results/latest
sanitize:
	mkdir -p build
	$(CXX) $(CPPFLAGS) -std=c++20 -O1 -g -Wall -Wextra -Wpedantic -Werror -pthread -fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie -no-pie tests/core_test.cpp -o build/core-test-asan
	./build/core-test-asan
	$(CXX) $(CPPFLAGS) -std=c++20 -O1 -g -Wall -Wextra -Wpedantic -Werror -pthread -fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie -no-pie $(SOURCES) -o build/prento-asan
	PRENTO_BINARY=$(CURDIR)/build/prento-asan python3 -m unittest discover -s tests -p 'test_*.py' -v
tsan:
	mkdir -p build
	$(CXX) $(CPPFLAGS) -std=c++20 -O1 -g -Wall -Wextra -Wpedantic -Werror -pthread -fsanitize=thread -fno-omit-frame-pointer -fno-pie -no-pie tests/core_test.cpp -o build/core-test-tsan
	./build/core-test-tsan
	$(CXX) $(CPPFLAGS) -std=c++20 -O1 -g -Wall -Wextra -Wpedantic -Werror -pthread -fsanitize=thread -fno-omit-frame-pointer -fno-pie -no-pie $(SOURCES) -o build/prento-tsan
	PRENTO_BINARY=$(CURDIR)/build/prento-tsan python3 -m unittest discover -s tests -p 'test_*.py' -v
qa-bundle:
	python3 scripts/bundle.py --results results/2026-11-04-qa --results results/2026-11-04-container --output dist/prento-qa.zip
clean:
	rm -rf build

# Go wire-layer targets; further port and comparison targets arrive by milestone.
GO ?= go
.PHONY: go-build go-test go-process-test go-race go-fuzz-smoke go-wire-interop go-mt-interop go-workload-parity go-mutation go-bench go-leak
go-build: | build
	cd go && $(GO) build -o ../build/prento-go ./cmd/prento
go-test: go-process-test
	cd go && $(GO) test ./...
go-process-test: go-build
	PRENTO_BINARY=$(CURDIR)/build/prento-go python3 -m unittest discover -s tests -p test_network.py -v
	PRENTO_BINARY=$(CURDIR)/build/prento-go python3 -m unittest discover -s tests -p test_scheduling.py -v
	PRENTO_BINARY=$(CURDIR)/build/prento-go python3 -m unittest discover -s tests -p test_service_priority.py -v
go-race:
	cd go && $(GO) test -race ./...
go-fuzz-smoke:
	cd go && $(GO) test ./internal/wire -run=^$$ -fuzz=FuzzDecode -fuzztime=30s -parallel=2
go-wire-interop: | build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) tests/fixtures/wire_fixture.cpp -o build/wire-fixture
	cd go && PRENTO_CPP_WIRE_FIXTURE=$(CURDIR)/build/wire-fixture $(GO) test ./internal/wire -run TestCPPInterop -count=1

go-mt-interop: | build
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) tests/fixtures/mt_fixture.cpp -o build/mt-fixture
	cd go && PRENTO_CPP_MT_FIXTURE=$(CURDIR)/build/mt-fixture $(GO) test ./internal/scenario -run ^TestCPPSequenceAcrossTwists$$ -count=1

go-workload-parity: build/prento go-build
	PRENTO_CPP_BINARY=$(CURDIR)/build/prento PRENTO_GO_BINARY=$(CURDIR)/build/prento-go python3 tests/test_go_workload_parity.py

go-mutation:
	python3 -m unittest discover -s scripts -p test_go_mutation_checks.py -v
	GO=$(GO) python3 scripts/go_mutation_checks.py

go-bench:
	cd go && $(GO) test ./... -run=^$$ -bench=. -benchmem

go-leak:
	cd go && $(GO) test -race ./internal/collector ./internal/producer ./internal/sink -run "^Test(GoroutineLeakProfileDetectsStrandedWorker|CollectorOwnedGoroutinesExit|ProducerOwnedGoroutinesExit|SinkOwnedGoroutinesExit)$$" -count=1

# Mixed-language correctness runs; select a new output path for each run.
INTEROP_STAMP ?= $(shell date -u +%Y%m%dT%H%M%SZ)
INTEROP_OUTPUT ?= results/local-interop-$(INTEROP_STAMP)
INTEROP_REPORT ?= $(INTEROP_OUTPUT)/PARITY-RESULTS.md
.PHONY: interop interop-test
interop-test: go-mt-interop
	PRENTO_CPP_MT_FIXTURE=$(CURDIR)/build/mt-fixture python3 -m unittest discover -s scripts -p test_interop.py -v
interop: go-build interop-test
	cmake -S . -B build-cmake -G Ninja -DCMAKE_BUILD_TYPE=Release
	cmake --build build-cmake
	python3 scripts/interop.py --cpp-binary $(CURDIR)/build-cmake/prento --go-binary $(CURDIR)/build/prento-go --output $(INTEROP_OUTPUT) --report $(INTEROP_REPORT) --duration-ms 5000
