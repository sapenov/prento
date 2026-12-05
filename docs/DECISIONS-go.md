# Go port decisions

Record each substantive decision, alternatives and rationale as the work proceeds. These are initial decisions; no port or measured comparison is implied.

## D1 — Preserve the existing workspace and C++ behavior

**Decision:** Work in an independent Prento clone within the writable workspace. Treat the C++ implementation as the source of truth; permit only documented build/test plumbing, fixtures or measurement adapters that do not alter algorithms or timing.

**Alternatives:** Modify the unrelated current checkout, or edit an existing clone outside the writable root. Both risk unrelated work or exceed the permitted write scope. An independent clone preserves both projects and supports review of the port.

## D2 — Reproduce the actual seeded generator

**Decision:** Exact message-set parity requires validating against C++ `std::mt19937_64` output and its `% 1000000` threshold. Select an implementation of that sequence in Go only after a source-derived test vector and parity spec exist.

**Alternatives:** Use `math/rand/v2` seeded identically, which is deterministic but does not reproduce the C++ random stream; compare only aggregate class proportions, which cannot establish per-ID parity. Do not silently relabel a different stream as parity.

## D3 — Report observed timing stages only

**Decision:** The existing outcome CSV exposes intended schedule, send and end timestamps, not every requested stage. Add explicitly documented instrumentation or report a stage unavailable. Maintain original semantics and account for measurement overhead.

**Alternatives:** Derive creation, enqueue, receive or completion timestamps from the existing three values or assign zeros as real observations. These would invent data or conflate different events. Any C++ output adapter or instrumentation must be documented and evaluated for fairness.

## D4 — Respect milestone and publication gates

**Decision:** Draft and audit source-referenced specs before Go implementation; preserve evidence and run required local gates before any push. Default to the requested `feat/go-port` draft PR only when gates pass.

**Alternatives:** Push an incomplete port or use historical published results as a fresh comparison. Neither would satisfy the requested validation. An unavailable tool or failed gate is recorded with exact commands and is not represented as passing.

## D5 — Verify wire bytes using production C++ code

**Decision:** A test-only fixture calls the existing C++ encoder and socket decoder; Go tests exchange bytes in both directions. The C++ fixture is compiled explicitly by `make go-wire-interop`. The Go package uses only the standard library.

**Alternatives:** Hard-code Go-only golden bytes or replace C++ framing with test code. A shared independent constant alone cannot show that both production implementations agree. The fixture adds no C++ runtime behavior.

## D6 — Own cancellation and record timer differences

**Decision:** Collector and sink own cancellable contexts for listener, session and backend shutdown, including unexpected listener errors; controlled TCP regressions cover these paths. Go sink service waits use a single interruptible timer. The collector monitor uses Go HTTP serving while preserving exposed paths and metric names.

**Alternatives:** Poll for stop at C++’s at-most-1 ms interval or use detached sessions. The Go timer is simple and promptly cancellable, but its wakeup and CPU behavior differ from the C++ polling loop. Record this difference and its measurement implications when comparing resources; it is not proof of performance parity. No C++ algorithms or timing were changed.

## D7 — Match the C++ workload and keep clock epochs separate

**Decision:** Implement the C++ MT19937-64 stream in Go and verify 625 values for each of five seeds against `std::mt19937_64`, then compare actual producer ID/class/size/worker/relative-schedule traces and validated TCP bodies. The Go producer anchors its timestamp numbers to wall time and advances them with monotonic elapsed time; its durations are computed within its own process.

**Alternatives:** Seed Go’s different generator or compare absolute timestamps from Go and C++ processes. The former changes message classes; the latter compares clock epochs that are not guaranteed to agree. Use normalized schedule offsets and producer-local durations instead. The Go producer allows already-started I/O to finish or reach its deadline on shutdown, as C++ does.

## D8 — Bound exceptional float parsing work

**Decision:** Reject inexact subnormal and nonzero underflow-to-zero inputs as observed with Linux C++ `std::stod`, while accepting tested exact subnormals and zero. Cap exact rational checks at 4096 characters.

**Alternatives:** Accept Go’s default underflow behavior, allow unbounded exact arithmetic, or depend on C library parsing. The first silently accepts configurations rejected by C++; the second permits excessive allocation, and the third complicates static, standard-library-only builds. This is not complete numeric parity: exact subnormal literals longer than 4096 characters and some glibc normal/subnormal rounding-boundary cases differ. Keep these limitations explicit.

## D9 — Isolate mutations and opt-in profiling

**Decision:** Generate each tagged mutant in a temporary Go module copy and require the corresponding baseline to pass, the mutant to compile, and the specific behavioral assertion to fail. The early-release mutation temporarily restores accounting after the tested operation so cleanup does not mask the intended assertion. Capture CPU/heap profiles only with `PRENTO_PROFILE_DIR` and keep those trials separate from comparisons.

**Alternatives:** Count any failing test or compile error as a detected mutation, mutate the checkout in place, or profile normal comparisons. Those could produce false confidence, disturb the working tree, or contaminate resource and latency measurements. Goroutine leak profiles are supplemented with explicit completion checks because the runtime profile does not detect every reachable blocked goroutine.

## D10 — Retain and independently validate the interop matrix

**Decision:** Run all four homogeneous/mixed role combinations in a pinned shared Linux runner; mixed labels identify producer then collector and use the C++ sink. Record each role’s binary hash and command, raw outcomes, collector counters and container limits. The final validator checks all cases and independently verifies seeded classes against an MT19937-64 oracle checked against C++.

**Alternatives:** Treat a short no-critical smoke as sufficient, infer success from process exit, or reuse grouped interop trials as a performance comparison. Those cannot establish the requested class coverage, delivery accounting or drift-controlled comparison. Keep the preliminary report with its weaker validator clearly labeled; the strengthened report is authoritative for this matrix.

## D11 — Preserve the original baseline and separate event diagnostics

**Decision:** Use a frozen executable built from the original C++ source before event instrumentation for the C++ comparison baseline. Use a separately identified, instrumented C++ executable only for matched tracing-off/on diagnostic trials, and retain Go diagnostics separately from baseline trials. Record executable and evidence hashes, and distinguish measured tracing overhead from the unmeasured cost of disabled instrumentation relative to the original binary.

**Alternatives:** Run the instrumented C++ source as the baseline or infer stage timestamps from the original three timestamps. Even disabled instrumentation adds runtime checks, and the original outcome CSV does not expose those stages. Neither alternative supports an unchanged baseline with observed stage data.

## D12 — Scope comparison estimates to their evidence

**Decision:** Resample adjacent C++/Go run pairs within each fixed seed, but independently resample the shuffled mode repeats within each fixed seed. State that intervals are conditional on the tested seeds. For the historical pre-send finding, use critical messages from priority push separately in burst and slow scenarios, and divide the equally weighted run-mean pre-send time by the equally weighted run-mean total time; resample each run's two components jointly. Distinguish directional priority evidence from replication of the historical 10.4% and 13.3% magnitudes, and leave magnitude or equivalence claims inconclusive without a predefined margin. Describe credit directions per scenario and leave the historical across-scenario consistency claim inconclusive without a decision criterion.

**Alternatives:** Treat shuffled same-number repeats as time-matched, combine all modes and scenarios into the historical pre-send figure, or interpret a nonsignificant difference as equivalence. Those choices can misstate uncertainty or compare a different quantity. Report tail P99 only with at least 1,000 completed messages in the run, alongside drops and unknowns; a completed-message percentile does not describe the uncompleted messages.

## D13 — Compile tracing out of the default C++ build

**Decision:** Make C++ event hooks a compile-time opt-in using `-DPRENTO_EVENT_TRACING=ON` in a separate CMake build. The default build excludes the hooks, event state and dispatch changes entirely. In the recorded GCC 13.3.0 Release environment, the rebuilt default executable matched the original benchmark SHA-256 `5c134f202b93f7dd60cf6a51a7066add0b89591ade260563c7f2b7609cfac1d0`, while the opt-in executable matched the recorded diagnostic SHA-256 `83fa4d968ecaf7a93e0259d7cd63b2229b14ed9079e3e39a8049b6bbd70c67fa`. These byte-for-byte matches apply to this toolchain and build configuration.

**Alternatives:** Leave runtime-disabled checks in the default build or substitute traced timings for baseline results. The former changes the default hot path; the latter conflates instrumentation overhead with the comparison. Historical traced data retain their original binary identity and stay separate from baseline measurements.
