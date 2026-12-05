# Prento in Go

The Go executable implements the producer, collector and sink and uses the same
wire protocol as the C++ implementation. See [protocol and behavior](../docs/PROTOCOL.md)
and the [recorded interoperability results](../compare/PARITY-RESULTS.md) for
scope and evidence. Run these commands from the repository root on Linux.

## Build and check

Install Go 1.27 and the C++ toolchain (C++20, CMake and Ninja), plus Python 3
for the real-process and cross-language tests:

```sh
make go-build
./build/prento-go --help
make go-test go-race go-leak go-fuzz-smoke go-mutation
(cd go && go vet ./...)
make go-wire-interop go-mt-interop go-workload-parity
```

`go-test` includes the real-TCP process suites; the other interoperability
targets compile C++ fixtures or a C++ executable. `make go-bench` runs Go
microbenchmarks. The optional container image is built from the repository root:

```sh
docker build -f go/Dockerfile -t prento-go:local .
```

The Dockerfile builds a static executable for the selected target platform.

## Run a trial

The shared harness starts the three services, waits for readiness, and saves the
CSV, logs, metrics and metadata. Choose a new output directory for every run:

```sh
python3 scripts/bench.py --impl go --go-binary build/prento-go \
  --output results/local-go-example --scenarios steady --seeds 42 --repeats 1
```

This runs all four admission and scheduling modes for the steady scenario.
The executable's `--help` and each subcommand's `--help` describe direct
service flags. The collector's credit budget limits reserved payload bytes; it
is not a bound on process RSS or kernel buffers.

## Interoperability and comparison

A full local interoperability run builds both implementations and exercises
all four homogeneous and mixed producer/collector combinations; mixed runs use
the C++ sink. It takes a fresh output path and writes an evidence report:

```sh
make interop INTEROP_OUTPUT=results/local-interop-example \
  INTEROP_REPORT=results/local-interop-example/PARITY-RESULTS.md
```

This is a correctness matrix, not a performance comparison. To reproduce a
paired performance comparison, follow the controls and commands in
[Go status and measurement notes](../docs/STATUS-go.md). The historical C++
results and the event-instrumented diagnostic C++ binary have distinct source
identities; use the preserved original C++ executable when reproducing the
historical baseline. A quick comparison is a functional smoke test, not a
performance finding.

For per-message producer stages from the separately instrumented diagnostic
trials, export their validated event records to a new CSV:

```sh
python3 scripts/export_events.py --input compare/data/diagnostic-g7 \
  --output diagnostic-messages.csv
```

This export contains diagnostic messages only, with absent events left blank;
it does not contain the baseline or tail trials. Its instrumented C++ binary
differs from the preserved original baseline. See the
[comparison report](../compare/REPORT.md) for provenance and measurement
overhead.

To build the C++ executable with event tracing enabled for new diagnostics, use
a separate build directory:

```sh
cmake -S . -B build-events -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DPRENTO_EVENT_TRACING=ON
cmake --build build-events
```

Tracing is off by default. Keep the event-enabled binary and its runs separate
from the comparison baseline, and record the binaries' SHA-256 identities.
