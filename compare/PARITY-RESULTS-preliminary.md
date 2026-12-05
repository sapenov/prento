> Preliminary: this report used an earlier validator that did not independently verify seeded classes. It is retained for provenance and is superseded by PARITY-RESULTS.md after strengthened validation.

# Cross-language parity results

PASS: all requested cases completed with matching logical workloads and zero producer drops or unknown outcomes.

64 trials, 35216 completed messages; seeds [42]; repeats 1.

C++ SHA-256: `5c134f202b93f7dd60cf6a51a7066add0b89591ade260563c7f2b7609cfac1d0`

Go SHA-256: `c743ef41f9529ac0e4509a6b768644c83da2454fb025f2099fd759feb6083985`

Mixed labels list producer then collector; the sink is C++ for both mixed directions. Role metadata and recorded command paths were checked against the supplied executable hashes. Timing comparisons are excluded; absolute clock epochs are not compared.

| Implementation | Scenario | Mode | Seed | Repeat | Critical | Bulk | Completed | Evidence |
|---|---|---|---:|---:|---:|---:|---:|---|
| cpp | burst | credit/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp/burst-seed-42-credit-fifo-1/run.json>) |
| cpp | burst | credit/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp/burst-seed-42-credit-priority-1/run.json>) |
| cpp | burst | push/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp/burst-seed-42-push-fifo-1/run.json>) |
| cpp | burst | push/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp/burst-seed-42-push-priority-1/run.json>) |
| cpp | outage | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/outage-seed-42-credit-fifo-1/run.json>) |
| cpp | outage | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/outage-seed-42-credit-priority-1/run.json>) |
| cpp | outage | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/outage-seed-42-push-fifo-1/run.json>) |
| cpp | outage | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/outage-seed-42-push-priority-1/run.json>) |
| cpp | slow | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/slow-seed-42-credit-fifo-1/run.json>) |
| cpp | slow | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/slow-seed-42-credit-priority-1/run.json>) |
| cpp | slow | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/slow-seed-42-push-fifo-1/run.json>) |
| cpp | slow | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/slow-seed-42-push-priority-1/run.json>) |
| cpp | steady | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/steady-seed-42-credit-fifo-1/run.json>) |
| cpp | steady | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/steady-seed-42-credit-priority-1/run.json>) |
| cpp | steady | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/steady-seed-42-push-fifo-1/run.json>) |
| cpp | steady | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp/steady-seed-42-push-priority-1/run.json>) |
| go | burst | credit/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go/burst-seed-42-credit-fifo-1/run.json>) |
| go | burst | credit/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go/burst-seed-42-credit-priority-1/run.json>) |
| go | burst | push/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go/burst-seed-42-push-fifo-1/run.json>) |
| go | burst | push/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go/burst-seed-42-push-priority-1/run.json>) |
| go | outage | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/outage-seed-42-credit-fifo-1/run.json>) |
| go | outage | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/outage-seed-42-credit-priority-1/run.json>) |
| go | outage | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/outage-seed-42-push-fifo-1/run.json>) |
| go | outage | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/outage-seed-42-push-priority-1/run.json>) |
| go | slow | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/slow-seed-42-credit-fifo-1/run.json>) |
| go | slow | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/slow-seed-42-credit-priority-1/run.json>) |
| go | slow | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/slow-seed-42-push-fifo-1/run.json>) |
| go | slow | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/slow-seed-42-push-priority-1/run.json>) |
| go | steady | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/steady-seed-42-credit-fifo-1/run.json>) |
| go | steady | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/steady-seed-42-credit-priority-1/run.json>) |
| go | steady | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/steady-seed-42-push-fifo-1/run.json>) |
| go | steady | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go/steady-seed-42-push-priority-1/run.json>) |
| cpp-go | burst | credit/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp-go/burst-seed-42-credit-fifo-1/run.json>) |
| cpp-go | burst | credit/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp-go/burst-seed-42-credit-priority-1/run.json>) |
| cpp-go | burst | push/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp-go/burst-seed-42-push-fifo-1/run.json>) |
| cpp-go | burst | push/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/cpp-go/burst-seed-42-push-priority-1/run.json>) |
| cpp-go | outage | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/outage-seed-42-credit-fifo-1/run.json>) |
| cpp-go | outage | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/outage-seed-42-credit-priority-1/run.json>) |
| cpp-go | outage | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/outage-seed-42-push-fifo-1/run.json>) |
| cpp-go | outage | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/outage-seed-42-push-priority-1/run.json>) |
| cpp-go | slow | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/slow-seed-42-credit-fifo-1/run.json>) |
| cpp-go | slow | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/slow-seed-42-credit-priority-1/run.json>) |
| cpp-go | slow | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/slow-seed-42-push-fifo-1/run.json>) |
| cpp-go | slow | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/slow-seed-42-push-priority-1/run.json>) |
| cpp-go | steady | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/steady-seed-42-credit-fifo-1/run.json>) |
| cpp-go | steady | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/steady-seed-42-credit-priority-1/run.json>) |
| cpp-go | steady | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/steady-seed-42-push-fifo-1/run.json>) |
| cpp-go | steady | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/cpp-go/steady-seed-42-push-priority-1/run.json>) |
| go-cpp | burst | credit/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go-cpp/burst-seed-42-credit-fifo-1/run.json>) |
| go-cpp | burst | credit/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go-cpp/burst-seed-42-credit-priority-1/run.json>) |
| go-cpp | burst | push/fifo | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go-cpp/burst-seed-42-push-fifo-1/run.json>) |
| go-cpp | burst | push/priority | 42 | 1 | 34 | 667 | 701 | [run metadata](<data/interop-g6/go-cpp/burst-seed-42-push-priority-1/run.json>) |
| go-cpp | outage | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/outage-seed-42-credit-fifo-1/run.json>) |
| go-cpp | outage | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/outage-seed-42-credit-priority-1/run.json>) |
| go-cpp | outage | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/outage-seed-42-push-fifo-1/run.json>) |
| go-cpp | outage | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/outage-seed-42-push-priority-1/run.json>) |
| go-cpp | slow | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/slow-seed-42-credit-fifo-1/run.json>) |
| go-cpp | slow | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/slow-seed-42-credit-priority-1/run.json>) |
| go-cpp | slow | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/slow-seed-42-push-fifo-1/run.json>) |
| go-cpp | slow | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/slow-seed-42-push-priority-1/run.json>) |
| go-cpp | steady | credit/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/steady-seed-42-credit-fifo-1/run.json>) |
| go-cpp | steady | credit/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/steady-seed-42-credit-priority-1/run.json>) |
| go-cpp | steady | push/fifo | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/steady-seed-42-push-fifo-1/run.json>) |
| go-cpp | steady | push/priority | 42 | 1 | 22 | 478 | 500 | [run metadata](<data/interop-g6/go-cpp/steady-seed-42-push-priority-1/run.json>) |

Success means these recorded trials matched and received ACKs; it is not a claim about all workloads, durable storage, or performance.
