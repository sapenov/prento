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
INTEROP_CPP_BINARY ?= $(CURDIR)/build-cmake/prento
INTEROP_GO_BINARY ?= $(CURDIR)/build/prento-go
.PHONY: interop interop-test
interop-test: go-mt-interop
	PRENTO_CPP_MT_FIXTURE=$(CURDIR)/build/mt-fixture python3 -m unittest discover -s scripts -p test_interop.py -v
interop: go-build interop-test
	cmake -S . -B build-cmake -G Ninja -DCMAKE_BUILD_TYPE=Release
	cmake --build build-cmake
	python3 scripts/interop.py --cpp-binary "$(INTEROP_CPP_BINARY)" --go-binary "$(INTEROP_GO_BINARY)" --output "$(INTEROP_OUTPUT)" --report "$(INTEROP_REPORT)" --duration-ms 5000

# Isolated Linux launcher for process CPU and peak-RSS measurements.
build/prento-usage: tools/prento_usage.cpp | build
	$(CXX) -std=c++20 -O2 -Wall -Wextra -Wpedantic -Werror $< -o $@

# Comparison outputs are immutable evidence. A small pointer records the last
# successfully executed comparison so a subsequent bare `make report` can
# find its input and the same executable identities. Explicit paths win.
CPP_BINARY ?= $(CURDIR)/build-cmake/prento
GO_BINARY ?= $(CURDIR)/build/prento-go
USAGE_BINARY ?= $(CURDIR)/build/prento-usage
COMPARE_STAMP ?= $(if $(filter compare-quick compare-full report,$(MAKECMDGOALS)),$(shell date -u +%Y%m%dT%H%M%SZ),)
COMPARE_STAMP := $(COMPARE_STAMP)
COMPARE_OUTPUT ?= results/local-comparison-$(COMPARE_STAMP)
COMPARE_INTEROP_OUTPUT ?= $(COMPARE_OUTPUT)-interop
COMPARE_INPUT ?= $(if $(filter file default undefined,$(origin COMPARE_OUTPUT)),,$(COMPARE_OUTPUT))
REPORT_OUTPUT ?= results/local-comparison-report-$(COMPARE_STAMP)
COMPARE_POINTER ?= results/local-comparison-latest.txt
DIAGNOSTICS ?=
DIAGNOSTIC_EXPORT ?=
DIAGNOSTIC_CPP_BINARY ?=
SATURATION ?=
ENGINEERING ?=
.PHONY: compare-quick compare-full
compare-quick:
	python3 scripts/compare_run.py --profile quick --cpp-binary "$(CPP_BINARY)" --go-binary "$(GO_BINARY)" --usage-binary "$(USAGE_BINARY)" --output "$(COMPARE_OUTPUT)"
	@mkdir -p "$$(dirname "$(COMPARE_POINTER)")"
	@printf '%s\n%s\n%s\n' "$(COMPARE_OUTPUT)" "$(CPP_BINARY)" "$(GO_BINARY)" > "$(COMPARE_POINTER)"

compare-full:
	python3 scripts/compare_run.py --profile full --cpp-binary "$(CPP_BINARY)" --go-binary "$(GO_BINARY)" --usage-binary "$(USAGE_BINARY)" --output "$(COMPARE_OUTPUT)"
	python3 scripts/interop.py --cpp-binary "$(CPP_BINARY)" --go-binary "$(GO_BINARY)" --output "$(COMPARE_INTEROP_OUTPUT)" --report "$(COMPARE_INTEROP_OUTPUT)/PARITY-RESULTS.md" --duration-ms 5000 --seeds 42 --repeats 1
	@mkdir -p "$$(dirname "$(COMPARE_POINTER)")"
	@printf '%s\n%s\n%s\n' "$(COMPARE_OUTPUT)" "$(CPP_BINARY)" "$(GO_BINARY)" > "$(COMPARE_POINTER)"

report:
	@if [ -n "$(COMPARE_INPUT)" ]; then \
		input="$(COMPARE_INPUT)"; cpp="$(CPP_BINARY)"; go="$(GO_BINARY)"; \
	elif [ -f "$(COMPARE_POINTER)" ]; then \
		{ IFS= read -r input; IFS= read -r cpp; IFS= read -r go; } < "$(COMPARE_POINTER)"; \
	else \
		python3 scripts/report.py results/latest; exit $$?; \
	fi; \
	python3 scripts/compare_report.py --input "$$input" --cpp-binary "$$cpp" --go-binary "$$go" --output "$(REPORT_OUTPUT)" $(if $(DIAGNOSTICS),--diagnostics "$(DIAGNOSTICS)") $(if $(DIAGNOSTIC_EXPORT),--diagnostic-export "$(DIAGNOSTIC_EXPORT)") $(if $(DIAGNOSTIC_CPP_BINARY),--diagnostic-cpp-binary "$(DIAGNOSTIC_CPP_BINARY)") $(if $(SATURATION),--saturation "$(SATURATION)") $(if $(ENGINEERING),--engineering "$(ENGINEERING)")
