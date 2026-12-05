# Go port status

Updated 2026-12-04. This file records observed results, not intended outcomes. See [EXECPLAN-go.md](EXECPLAN-go.md) for the plan and [DECISIONS-go.md](DECISIONS-go.md) for choices.

## Current state

| Area | Status | Verification / next step |
|---|---|---|
| G0 baseline | Passed | `docker build --target qa -t prento-go-baseline:qa .` passed its CMake core test (1/1); `docker run --rm prento-go-baseline:qa make test` passed 18 core checks and 27 Python tests in 10.655 seconds. |
| G0 inventory and plan | Recorded | Source, tests, scripts, build, CI, scenario and historical evidence are inventoried in the execution plan; historical raw data are not fresh results. |
| G1 specs | Drafted and audited | Source-referenced protocol and behavior written; parity checklist contains all 27 named Python tests and all 29 distinct CLI options (checked against source); the 18 core assertions are inventoried by behavior. Go counterparts and remaining gaps are tracked in PARITY.md. |
| G2 wire | Verified within scope | `make go-build go-test go-wire-interop` passes in Go 1.27.4 Docker; the fixture exercises C++ encode and decode against Go. The wire package race and decoder fuzz smoke checks also pass; full-port gates remain pending. |
| G3 collector and sink | Implemented; focused checks pass | `make go-build go-test go-wire-interop go-race` and `go vet ./...` passed in Go 1.27.4 Docker. Controlled-time and real-TCP tests cover gate policies, credits, backend recovery and service/shutdown paths. Full C++/Go service interop and all test parity remain pending. |
| G4 producer | Implemented; focused checks pass | `make go-build go-test go-race go-wire-interop go-mt-interop go-workload-parity test` and `go vet ./...` passed in Go 1.27.4 Docker. The C++ suite had 27 passing tests plus the new cross-language test skipped in ordinary discovery; the cross-language target ran it separately and passed. A controlled-time cancellation test passes; full service interop remains pending. Extreme float parsing still has known C++ differences at the normal/subnormal rounding boundary and for exact subnormal literals over 4096 characters. |
| G5 tests | Scoped verification passed | `make go-test go-race go-fuzz-smoke go-mutation go-leak go-bench` passed in Go 1.27.4 Docker. The unchanged 16 network and scheduling Python tests passed against the Go binary. Five tagged mutants failed their intended assertions; leak-profile control detected a stranded worker. Additional core tests cover reservation misuse, quota reset, session reuse and controlled-time pause cases. Full-service cross-language interoperability remains G6. |
| G6–G8 | Pending | Cross-language service interoperability, comparisons, CI, reports and publication remain unverified. |
| Toolchain | Available in Docker | `golang:1.27-bookworm` reports Go 1.27.4; the native Windows Go installation is older. |

The unchanged C++ QA image was rerun after G3: `docker run --rm prento-go-baseline:qa make test` passed 18 core checks and 27 Python tests in 10.781 seconds.

A short steady smoke run (`--duration-ms 300 --rate 20 --seeds 42 --repeats 1`) completed 6/6 messages in each mode with no drops or unknown outcomes. Its raw output is retained locally under `results/local-go-g4/` (ignored by Git); it is not a performance comparison. Reproduce with the existing runner and a fresh output directory, e.g. `python3 scripts/bench.py --binary build/prento-go --output results/local-go-g4-retry --scenarios steady --seeds 42 --repeats 1 --duration-ms 300 --rate 20`.

An opt-in profile run is retained locally under `results/local-go-profile/` with run data under `results/local-go-profile-run/`; `go tool pprof` successfully read CPU and heap profiles. It used `PRENTO_PROFILE_DIR` and is diagnostic, not comparison evidence. The leak profile detects only certain unreachable waits; explicit goroutine completion checks supplement it.

The original recorded benchmark results are historical references only. No fresh C++ or Go comparison, effect size, confidence interval, replication verdict, or P99 result has been established in this work.

## Commands to complete the gates

Run from the repository root in a suitable Linux environment. `interop` and comparison targets are planned and do not yet exist.

```sh
# Existing C++ baseline (passed in this environment)
docker build --target qa -t prento-go-baseline:qa .
docker run --rm prento-go-baseline:qa make test

# Checks available now (in a Go 1.27 + C++ Linux toolchain)
make go-build go-test go-race go-fuzz-smoke go-mutation go-leak go-bench go-wire-interop go-mt-interop go-workload-parity

# Full Go local gates, once implemented
make go-build go-test go-race go-fuzz-smoke go-mutation interop compare-quick report

# Full comparison, once implemented
make compare-full
```

For environments without a native Linux toolchain, the repository's QA container provides the build tools. Record actual output and exit codes after each subsequent execution. The requested Docker and cross-language gates must be run before any push; if unavailable, record the exact blocked commands and stop short of publication.

Known fidelity risks: the matching MT19937-64 stream is verified only for tested vectors and workloads; the current C++ outcome schema does not observe all requested timestamps. Missing measurements must not be fabricated.
