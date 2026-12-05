# Working on Prento

[DESIGN.md](DESIGN.md) describes the architecture; [README.md](README.md) covers setup and operation.

- Preserve the four combinations: push/credit × FIFO/priority. A fair comparison changes one variable at a time.
- No Homa transport dependency, production capacity claim, universal latency guarantee or exactly-once claim.
- `make test` verifies real TCP processes plus accounting and core invariants. `make sanitize` runs address/undefined sanitizers separately from release builds. Run new behavior tests before implementation.
- No silent drops: preserve one terminal outcome per generated logical ID. A missing ACK means delivery can be unknown. Never equate socket receipt with sink completion or durability.
- Native process RSS does not include all kernel socket memory. Synthetic queued payload bytes are logical sizes, not materialized allocations.
- Batches are non-preemptive. Priority classes are workload labels, not a production alert classifier.
- Raw benchmark runs, configuration and environment must accompany results. Never replace measurements with estimated improvements. Do not overwrite nonempty run directories.
- Before packaging claims, run the relevant Docker target and demo. Kubernetes manifests alone do not establish multi-node scalability.
- Record engineering decisions and verification in docs/ENGINEERING.md. Do not invent execution results or human review decisions.

## Go port

- Treat C++ behavior as authoritative. Finish and audit `docs/PROTOCOL.md`, `docs/BEHAVIOR.md` and `docs/PARITY.md` before writing Go; keep C++ algorithms and timing unchanged.
- Maintain `docs/EXECPLAN-go.md`, `docs/STATUS-go.md` and `docs/DECISIONS-go.md` at each milestone. Record observations and unavailable checks honestly, including provenance for comparison results.
- Preserve deterministic message sets, wire interoperability and explicit unknown outcomes; identical seeds alone do not make different random generators equivalent. Run the requested local gates before any push.
