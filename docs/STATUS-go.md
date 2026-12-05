# Go port status

Updated 2026-12-05. This file records observed results, not intended outcomes. See [EXECPLAN-go.md](EXECPLAN-go.md) for the plan and [DECISIONS-go.md](DECISIONS-go.md) for choices.

## Current state

| Area | Status | Verification / next step |
|---|---|---|
| G0 baseline | Passed | `docker build --target qa -t prento-go-baseline:qa .` passed its CMake core test (1/1); `docker run --rm prento-go-baseline:qa make test` passed 18 core checks and 27 Python tests in 10.655 seconds. |
| G0 inventory and plan | Recorded | Source, tests, scripts, build, CI, scenario and historical evidence are inventoried in the execution plan; historical raw data are not fresh results. |
| G1 specs | Drafted and audited | Source-referenced protocol and behavior written; parity checklist contains all 27 named Python tests and all 29 distinct CLI options (checked against source); the 18 core assertions are inventoried by behavior. Go counterparts and remaining gaps are tracked in PARITY.md. |
| G2 wire | Verified within scope | `make go-build go-test go-wire-interop` passes in Go 1.27.4 Docker; the fixture exercises C++ encode and decode against Go. The wire package race and decoder fuzz smoke checks also pass; full-port gates remain pending. |
| G3 collector and sink | Implemented; focused checks pass | `make go-build go-test go-wire-interop go-race` and `go vet ./...` passed in Go 1.27.4 Docker. Controlled-time and real-TCP tests cover gate policies, credits, backend recovery and service/shutdown paths. The recorded cross-language service matrix is verified in G6; broader parity remains limited to the documented tests. |
| G4 producer | Implemented; focused checks pass | `make go-build go-test go-race go-wire-interop go-mt-interop go-workload-parity test` and `go vet ./...` passed in Go 1.27.4 Docker. The C++ suite had 27 passing tests plus the new cross-language test skipped in ordinary discovery; the cross-language target ran it separately and passed. A controlled-time cancellation test and the recorded G6 service matrix pass. Extreme float parsing still has known C++ differences at the normal/subnormal rounding boundary and for exact subnormal literals over 4096 characters. |
| G5 tests | Scoped verification passed | `make go-test go-race go-fuzz-smoke go-mutation go-leak go-bench` passed in Go 1.27.4 Docker. The unchanged 16 network and scheduling Python tests passed against the Go binary. Five tagged mutants failed their intended assertions; leak-profile control detected a stranded worker. Additional core tests cover reservation misuse, quota reset, session reuse and controlled-time pause cases. The recorded G6 cross-language matrix also passed. |
| G6 interop | Verified within the recorded matrix | 64 five-second trials over four scenarios, four modes and four role combinations completed 35,216 messages with zero drops/unknowns. The final validator checked seeded workloads, both classes, role hashes, raw counters and evidence completeness; see [PARITY-RESULTS.md](../compare/PARITY-RESULTS.md) and [provenance](../compare/data/interop-g6/provenance.json). Mixed directions use the C++ sink. |
| G7 comparison | Integrated report validated | [REPORT.md](../compare/REPORT.md) validates and reports the 288-trial baseline, 16 tail runs, and separate diagnostics, saturation and engineering evidence. The G7 interop matrix also passed. Results are conditional on the recorded host and workloads. |
| G8 CI and publication | Local quick gate passed; publication pending | The Go workflow and local checks exist. `make compare-quick report` exited zero; the output is a functional smoke test. C++ compile-time opt-in tracing passed the checks below; fresh post-change `make test`, 29 report tests and Go vet passed in Docker. Remaining local gates, push and draft PR are pending. |
| Toolchain | Available in Docker | `golang:1.27-bookworm` reports Go 1.27.4; the native Windows Go installation is older. |

The unchanged C++ QA image was rerun after G3: `docker run --rm prento-go-baseline:qa make test` passed 18 core checks and 27 Python tests in 10.781 seconds.

A short steady smoke run (`--duration-ms 300 --rate 20 --seeds 42 --repeats 1`) completed 6/6 messages in each mode with no drops or unknown outcomes. Its raw output is retained locally under `results/local-go-g4/` (ignored by Git); it is not a performance comparison. Reproduce with the existing runner and a fresh output directory, e.g. `python3 scripts/bench.py --binary build/prento-go --output results/local-go-g4-retry --scenarios steady --seeds 42 --repeats 1 --duration-ms 300 --rate 20`.

An opt-in profile run is retained locally under `results/local-go-profile/` with run data under `results/local-go-profile-run/`; `go tool pprof` successfully read CPU and heap profiles. It used `PRENTO_PROFILE_DIR` and is diagnostic, not comparison evidence. The leak profile detects only certain unreachable waits; explicit goroutine completion checks supplement it.

G6 used one shared 4-CPU, 1-GiB container (no swap), 512 PID limit, and `GOMEMLIMIT=921MiB` per Go process. C++ used CMake Release; Go used default build flags. The grouped interoperability runs are correctness evidence, not an alternating performance comparison. The earlier preliminary report is retained and labeled as superseded because it used a weaker seed validator.

The original recorded benchmark results are historical references only. The fresh [integrated comparison report](../compare/REPORT.md) presents separate effect sizes, intervals, verdicts and qualified tail results; publication is pending.

## Commands to complete the gates

Run from the repository root in a suitable Linux environment. `interop` and comparison targets select fresh timestamped output by default; existing evidence is never replaced. Comparison requires separately built C++, Go and usage-launcher executables. For the recorded C++ baseline, use the preserved pre-instrumentation executable. The separate event-enabled diagnostic binary has a different identity. The current CMake Release build with tracing disabled reproduced the recorded baseline SHA-256; enabling `PRENTO_EVENT_TRACING` reproduced the diagnostic SHA-256 in the verified runner.

```sh
# Existing C++ baseline (passed in this environment)
docker build --target qa -t prento-go-baseline:qa .
docker run --rm prento-go-baseline:qa make test

# Checks available now (in a Go 1.27 + C++ Linux toolchain)
make go-build go-test go-race go-fuzz-smoke go-mutation go-leak go-bench go-wire-interop go-mt-interop go-workload-parity

# Build default comparison inputs. For a faithful baseline, point CPP_BINARY
# to an executable built from the preserved original C++ source instead.
cmake -S . -B build-cmake -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-cmake --target prento
make go-build build/prento-usage

# Full Go local gates (supply the preserved C++ executable when appropriate)
make go-build go-test go-race go-fuzz-smoke go-mutation interop compare-quick report

# Example with explicitly selected frozen executables and fresh evidence paths
make compare-full CPP_BINARY=/path/to/original-prento-cpp \
  GO_BINARY=/path/to/prento-go USAGE_BINARY=/path/to/prento-usage \
  COMPARE_OUTPUT=results/local-comparison-full-1
make report COMPARE_INPUT=results/local-comparison-full-1 \
  CPP_BINARY=/path/to/original-prento-cpp GO_BINARY=/path/to/prento-go \
  REPORT_OUTPUT=results/local-comparison-report-full-1
```

Run both implementations sequentially under the same constrained Linux runner; the Make targets do not create the container or attest its image. Successful comparison execution updates the small `results/local-comparison-latest.txt` pointer, which lets a subsequent bare `make report` find that run and its executable paths. `COMPARE_INPUT` explicitly selects another comparison; without either a comparison input or pointer, `make report` retains its original `results/latest` behavior. Reports use fresh output directories and refuse to replace existing report files. Optional report variables `DIAGNOSTICS`, `DIAGNOSTIC_CPP_BINARY`, `SATURATION`, and `ENGINEERING` select separate evidence sets; diagnostics must never be substituted for baseline samples. A completed runner is execution evidence, not a validated comparison until `make report` succeeds.

`make compare-full` also runs the one-seed, one-repeat interoperability matrix using the same selected C++ and Go binaries. Its independent data and parity report go to `COMPARE_INTEROP_OUTPUT`, which defaults to `$(COMPARE_OUTPUT)-interop`; the target updates the latest-comparison pointer only after both runs succeed. To finish a full comparison already started directly with `compare_run.py`, run `python3 scripts/interop.py --cpp-binary /path/to/original-prento-cpp --go-binary /path/to/prento-go --output results/local-comparison-full-1-interop --report results/local-comparison-full-1-interop/PARITY-RESULTS.md --duration-ms 5000 --seeds 42 --repeats 1` in the same constrained runner after the performance trials end. Interop trials are correctness evidence and are not mixed into performance statistics.

For environments without a native Linux toolchain, the repository's QA container provides the build tools. Record actual output and exit codes after each subsequent execution. The requested Docker and cross-language gates must be run before any push; if unavailable, record the exact blocked commands and stop short of publication.

Known fidelity risks: the matching MT19937-64 stream is verified only for tested vectors and workloads; the current C++ outcome schema does not observe all requested timestamps. Missing measurements must not be fabricated.

## G7 results and remaining gates (2026-12-05)

The final quick comparison used the frozen original C++ binary SHA-256 `5c134f202b93f7dd60cf6a51a7066add0b89591ade260563c7f2b7609cfac1d0` and Go binary SHA-256 `8a8ee7fd4cef771b702ea1ec172d82e5b36d0a8d4237408feb329f9acb50639a`. Its independently validated 32 trials completed 17,608 of 17,608 messages with zero drops or unknowns. This is a functional check, not performance evidence. A subsequent `make compare-quick report` gate exited zero: its [32 trials](../compare/data/quick-gate-g7/comparison.json) completed 17,608 of 17,608 messages with zero drops or unknowns; its report is retained locally at `results/local-quick-gate-report-g7/REPORT.md`.

The fresh [full comparison manifest](../compare/data/full-g7/comparison.json) records 288 original-scenario trials with 158,472 of 158,472 messages completed and zero drops or unknown outcomes. The integrated [report](../compare/REPORT.md) was generated after validation of the baseline and separate evidence. The same run executed 16 longer burst/slow tail cases, each with at least 1,000 completed critical messages (minimum 1,461). Across those tail cases, 566,472 of 763,840 generated messages completed, with 197,368 producer drops and zero unknown outcomes. Any tail P99 describes completed messages only; the losses make it unsuitable as an unconditional latency or delivery SLO. Each tail case has one run, so its run-level confidence interval is unavailable.

The separate [G7 interop report](../compare/data/interop-g7/PARITY-RESULTS.md) validated 64 five-second trials and 35,216 completions, with zero drops or unknowns, using the same frozen comparison binaries. Mixed directions use the C++ sink. These grouped correctness trials are not performance samples.

Separate [event diagnostics](../compare/data/diagnostic-g7/event-diagnostics.json) completed 64 trace-off/on trials; the validated [event export](../compare/data/diagnostic-g7-events.csv) contains 17,608 observed trace-on message rows. The [saturation sweep](../compare/data/saturation-g7/saturation.json) executed 16 trials; the integrated report validated it and records an observed plateau with backlog in seven of eight implementation/mode cases, with C++ credit/priority inconclusive under the predeclared criteria. This is one 30-second observation per offered rate, not a universal capacity claim. [Engineering collection](../compare/data/engineering-g7/engineering.json) was also validated in the integrated report. None of these separate datasets replaces a baseline sample.

In the pinned Linux runner, `make go-build go-test go-race go-fuzz-smoke go-mutation go-wire-interop go-mt-interop go-workload-parity go-leak test` passed. The C++ core reported 18 checks; Python discovery reported 52 tests with nine fixture-dependent skips. The 30-second fuzz run executed 1,283,078 cases and five tagged mutations were caught. Separate fixture and process checks supply additional coverage; skips are not counted as passes. Comparison/report, event, saturation and engineering script unit tests passed. The integrated report validates engineering data as a separate dataset.

A separately instrumented C++ binary supplied the recorded event diagnostics; that binary differs from the unchanged baseline. A subsequent C++ change makes instrumentation a compile-time opt-in: the default CMake Release executable reproduced baseline SHA-256 `5c134f202b93f7dd60cf6a51a7066add0b89591ade260563c7f2b7609cfac1d0`, while the `PRENTO_EVENT_TRACING=ON` executable reproduced diagnostic SHA-256 `83fa4d968ecaf7a93e0259d7cd63b2229b14ed9079e3e39a8049b6bbd70c67fa`. Both builds passed CTest, and six event tests passed. Fresh post-change `make test` (including 18 core checks), 29 report tests and Go vet exited zero in Docker. The event-build verification used CMake Release builds in `/src/results/local-cpp-optin/default` and `/src/results/local-cpp-optin/tracing` in the Linux runner. Both CTest runs passed 1/1; six event tests passed with fixture `/src/results/local-cpp-optin/events-fixture` and the frozen Go executable. The following commands reproduce the build and event-test configuration:

```sh
cmake -S . -B results/local-cpp-optin/default -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build results/local-cpp-optin/default
cmake -S . -B results/local-cpp-optin/tracing -G Ninja -DCMAKE_BUILD_TYPE=Release -DPRENTO_EVENT_TRACING=ON
cmake --build results/local-cpp-optin/tracing
c++ -std=c++20 -O2 -pthread -Iinclude tests/fixtures/events_fixture.cpp -o results/local-cpp-optin/events-fixture
PRENTO_CPP_BINARY=$PWD/results/local-cpp-optin/default/prento \
  PRENTO_CPP_EVENTS_BINARY=$PWD/results/local-cpp-optin/tracing/prento \
  PRENTO_CPP_EVENTS_FIXTURE=$PWD/results/local-cpp-optin/events-fixture \
  PRENTO_GO_BINARY=$PWD/build/frozen/prento-go-8a8ee7fd4cef771b702ea1ec172d82e5b36d0a8d4237408feb329f9acb50639a \
  python3 -m unittest tests.test_events -v
```

Python integration separately reported 53 tests in 17.2 seconds, including three skips. Skips are not passes.

The original baseline outcome schema cannot supply all requested per-message stages; the diagnostic export is a separate, limited dataset and does not reconstruct missing baseline timestamps. Fresh startup samples do not control operating-system caches. Go image size uses a static scratch-image executable distinct from the default-flags comparison binary.
