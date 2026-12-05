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
