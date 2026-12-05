# Go port execution plan

This is a living plan. The current C++ source is the reference; changing its algorithms or timing is out of scope. Record decisions and alternatives in [DECISIONS-go.md](DECISIONS-go.md), evidence and pending commands in [STATUS-go.md](STATUS-go.md), and update both at each milestone. No results below are implied by the plan itself.

## Milestones and gates

| Milestone | Deliverable | Validation / exit criterion |
|---|---|---|
| G0 Read and plan | Inventory, this plan, status, decisions and AGENTS guidance. Read source, tests, docs, scripts, containers, CI and results tooling. | Existing C++ release build and `make test` pass; record environment and output. |
| G1 Specs | Source-referenced protocol, behavior and comprehensive parity checklist, before writing Go. | Audit every C++ test, configuration option, metric and behavior against the checklist. |
| G2 Wire | Standard-library Go framing, checksum, decoder fuzz target and shared C++/Go golden fixtures. | Cross-decode fixtures in both directions; `make go-build go-test go-fuzz-smoke`. |
| G3 Collector | Budget, admission and ready scheduling, credits and sink implementation; document Go design. | Unit and controlled-time tests exercise policy, fairness, reservation and shutdown. |
| G4 Producer | Deterministic schedule and class mix, bounded queues, both transport modes and metrics. | Unit tests and a local end-to-end trial pass; compare generated sets with C++. |
| G5 Test parity | Port C++ tests and add Go race, leak, fuzz and five meaningful mutation checks; add benchmarks. | `make go-test go-race go-fuzz-smoke go-mutation go-bench` and C++ `make test`. |
| G6 Interop | Bidirectional cross-language runs in all modes and outcome parity report. | `make interop`; all messages complete with verified checksums, or report failures without claiming success. |
| G7 Comparison | Extend existing runner and report from fresh, alternating, equally constrained trials. Include tail extension, resources, uncertainty, and replication verdicts. | `make compare-quick compare-full report`; inspect data, charts, sample sizes and conclusions. |
| G8 CI, docs and push | Pin Go workflow actions to SHAs, document commands and results, run all gates. | `make go-build go-test go-race go-fuzz-smoke go-mutation interop compare-quick report` and existing C++ build/tests pass locally. Then push `feat/go-port` and open a draft PR; never merge or force-push. |

The full comparison is 4 scenarios × 4 modes × 3 seeds × 3 repeats per implementation, plus one-seed/one-repeat cross-language runs per scenario, mode and direction, and burst/slow tail variants with at least 1,000 critical messages each. Trials must alternate implementations, use the same limits and warm-up, and preserve raw evidence. Do not report P99 for fewer than 1,000 samples.

## Initial inventory

- `include/prento/core.hpp` contains the byte budget, fit-aware selector and FNV-1a; `net.hpp` defines TCP framing, deadlines and connections; `app.hpp`, `threads.hpp` and `timing.hpp` provide common lifecycle, thread and time utilities. `src/main.cpp`, `producer.cpp`, `collector.cpp` and `sink.cpp` implement a single three-command binary.
- `tests/core_test.cpp` exercises budget, selector, checksum, thread reclamation and timed pause. Python suites cover real TCP, admission and service order, reporting, benchmark orchestration, diagnostics and bundle integrity. `scripts/mutation_checks.py` tests disabled admission priority, disabled service priority and a premature credit grant.
- `scripts/bench.py` defines `steady`, `burst`, `slow` and `outage` and orchestrates trials; `scripts/report.py` analyzes outputs; bundle and verification scripts handle evidence packaging. `Dockerfile`, `compose.yaml`, `deploy/`, `CMakeLists.txt`, `Makefile` and `.github/workflows/` specify build and operational paths. `results/` and `qa/` contain historical evidence, not fresh comparison results.
- Producer outcomes currently contain `intended_ns`, `send_ns` and `end_ns`, not all of the requested stage timestamps. A comparison must add truthful instrumentation or clearly mark unavailable fields; it cannot infer them from aggregate latency.

## Progress log

- 2026-12-04: Work started in a fresh workspace clone to avoid modifying another checkout. The C++ QA Docker build passed its CMake core test (1/1), and `make test` in that image passed 18 core checks and 27 Python tests. The Go Docker image reports Go 1.27.4. The Go port, interop checks and comparisons remain pending; see status for commands.
- 2026-12-04: Drafted source-referenced protocol, behavior, parity and Go design. An inventory check found all 27 Python tests and all 29 distinct C++ CLI option names in PARITY.md; core checks are listed by behavior. No Go implementation has been written.

- 2026-12-04: Implemented the Go wire package and a fixture using the C++ encoder and decoder. Go build, unit, race, fuzz and cross-language frame checks passed in the Go 1.27.4 container; no collector or producer exists yet.

- 2026-12-04: Added collector gate, TCP service, sink, and command/config parsing for those services. Go build, unit, race, wire interop and vet checks passed; C++ `make test` again passed 18 core checks and 27 Python tests. Producer, whole-system interop and comparative results remain pending.

- 2026-12-04: Added Go producer and C++-compatible MT19937-64. C++/Go streams and actual producer workloads match for the tested seeds and scenarios. A retained short Go-only smoke completed 6/6 in each mode; build, current tests, race, wire and PRNG fixtures, workload parity, C++ tests and vet passed. Full cross-language service interop and comparison remain pending.

- 2026-12-04: Go process tests, race checks, a 30-second fuzz run, five tagged mutations, leak-profile controls, and microbenchmarks passed. Captured separate CPU/heap profiles. The subsequent core-test audit added reservation, quota, session-reuse and controlled-time coverage; a fresh full Go race suite and vet passed. Service interop and comparison remain pending.

- 2026-12-04: Full interop matrix completed and was independently revalidated with the C++-verified seeded oracle: 64 trials, 35,216 completions, zero drops/unknowns. Raw evidence and role hashes are retained under `compare/data/interop-g6`; this is not the alternating comparison.

- 2026-12-05: The fresh original-scenario comparison completed 288 trials and 158,472/158,472 messages without drops or unknowns; preliminary independent validation succeeded. All 16 longer tail runs reached at least 1,000 completed critical messages, but had 197,368 producer drops in aggregate, so completed-message tail statistics are conditional. A separate G7 interop matrix validated 64 trials and 35,216 completions without drops or unknowns. Trace-off/on diagnostics completed and exported 17,608 observed message rows to [the diagnostic CSV](../compare/data/diagnostic-g7-events.csv). The [integrated report](../compare/REPORT.md) was generated after validation of the baseline and separate diagnostic, saturation and engineering evidence. `make compare-quick report` exited zero on 32 functional-smoke trials (17,608/17,608 completed, no drops or unknowns). The subsequent C++ compile-time opt-in tracing change reproduced the recorded default baseline and event-enabled diagnostic executable SHA-256 values; both CTest builds and six event tests passed. The requested local gates, fresh post-change `make test`, 29 report tests and Go vet passed in Docker. Push, draft PR and remote CI are pending. See [STATUS-go.md](STATUS-go.md) for evidence and limitations.

## Surprises and open work

- 2026-12-05: Pushed `feat/go-port` and opened [draft PR #1](https://github.com/sapenov/prento/pull/1). GitHub Actions started for the pushed head and PR; inspect the PR for current remote check results.

- The current workspace initially contained a different project. The independent Prento clone has its own Git history and rules.
- C++ uses seeded `std::mt19937_64` and a modulo threshold for class selection. Go `math/rand/v2` does not generate the same stream from the same seed: implement or otherwise verify the actual C++ sequence before claiming identical message sets.
- C++ provides fewer timestamp stages than the requested comparison schema; instrumentation must retain the distinction between actual observations and missing values.
- A Go image being available does not establish that local race, fuzz, leak profiling, interop, or full Docker comparison gates have passed.
