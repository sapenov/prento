# C++ behavior specification

This document describes the current C++ source, not the previously recorded measurement snapshot. Line references are repository-relative. Configuration defaults below distinguish executable defaults from the benchmark runner's defaults. All timings are subject to OS scheduling; batches are non-preemptive.

## Producer workload and queues

`producer` defaults to a global 200 batches/s, 5% critical, 3,000 ms offered-load duration, 16 workers, 128 queued items per worker, 256-byte critical and 32,768-byte bulk payloads, 100 ms start delay and seed 42 (`src/producer.cpp:23-38`). The benchmark supplies its own defaults, including 100 batches/s and 16 queued items (`scripts/bench.py:148-166`).

The generator uses one `std::mt19937_64` seeded by `seed`; for every generated batch it chooses critical when `random() % 1000000` is less than the truncated `critical-fraction * 1000000`. IDs start at 1; workers are chosen round-robin `(id-1) % producers`. Intended times start at monotonic now plus start delay and advance by the truncated integer nanoseconds `1e9 / (rate * multiplier)`. For the interval whose current offset is at least 30% and below 50% of duration, the multiplier is `burst-factor`, otherwise 1. The generator waits until each intended time, checking stop and sleeping at most 10 ms per step; lateness does not reset the schedule (`src/producer.cpp:84-109`). A different PRNG, even if seeded identically, does not produce the same class sequence.

Each worker has an independent FIFO queue holding header metadata and logical byte counts. If it already has `queue-items` entries, the new item gets a `producer_drop` outcome; otherwise it is appended. A worker removes the head before processing; its in-flight batch is therefore outside the queue item limit. The sum of per-worker peak logical queued bytes is reported, not materialized queue payload memory (`src/producer.cpp:14-21,53-63,99-106,114-117`).

One worker and persistent TCP connection handle at most one outstanding batch at a time. On dequeue it creates a payload of `bytes` repetitions of byte `id % 251`, computes the checksum, lazily connects if needed, sends the header, waits for a matching full-batch grant in credit mode, sends the payload, and waits for a matching ACK. On any exception it closes the connection and records `failed_unknown`; there is no retry. Success records `completed` (`src/producer.cpp:64-81`).

## Admission, scheduling, credits and service

The collector validates ANNOUNCE type, positive length, maximum batch length, and agreement with its configured admission mode; invalid announcements are rejected. Each valid announcement receives a collector-local increasing ticket. Admission and service have separate selector instances and independent streaks (`src/collector.cpp:13-21,104-117`).

The ticket identifies a collector request; it is not a sort key. The ticket is assigned under the gate mutex, which is then released before `acquire` locks it again and appends the item to `waiting`. Concurrent handlers can therefore enter the waiting vector in a different order from ticket assignment. Selection uses vector order, and ready order is likewise the order in which requests enter `begin`, not producer ID order (`src/collector.cpp:22-26,35-37,112-114`; `include/prento/core.hpp:40-50`).

The admission selector examines waiting announcements that fit in remaining reservation capacity. FIFO chooses the earliest fitting entry. Priority chooses the earliest fitting critical entry unless the critical streak has reached the quota and a bulk entry fits, in which case it chooses the earliest fitting bulk entry; if no critical fits, it chooses the earliest fitting bulk. A served critical increments the streak up to the quota; a served bulk resets it to zero. Skipping non-fitting entries means bulk opportunities are not a bounded-wait guarantee (`include/prento/core.hpp:31-52`). Admission reserves the entire nonzero payload before reading it, counts admitted batches and bytes, and waits no longer than `timeout-ms`; closed or timed-out waiters are removed and rejected (`src/collector.cpp:22-34`; `include/prento/core.hpp:11-28`).

Push sends the body without waiting for permission; TCP and kernel buffers may already contain it when the collector waits for space. Credit sends the same announcement but waits for a full-size matching GRANT, emitted only after reservation. A reservation covers a whole batch, not packets or partial credits; it is released after processing succeeds or fails, before the collector sends its final ACK or REJECT. Consequently an ACK write failure can occur after sink completion and after release (`src/producer.cpp:70-80`; `src/collector.cpp:114-135`).

Once a complete payload passes checksum, it enters a second ready-work selector, using the same FIFO or priority rule but its own streak. It chooses with the full budget limit as the fit parameter and only while no other batch is busy. Service is serialized and non-preemptive, so no new work can interrupt the selected batch; a service waiter also times out. The collector forwards the header and body on a shared, lazily connected backend socket and requires an ACK with the same ID. Backend failures reset that socket; success or failure releases the reservation, updates counters and produces ACK or REJECT to the producer (`src/collector.cpp:35-47,115-135`).

Collector defaults are a 1 MiB reservation limit, 64 KiB maximum batch, FIFO, push, quota 4, 5-second timeouts and 128 clients (`src/collector.cpp:61-73`). The benchmark instead supplies a default 262,144-byte reservation budget and sets maximum batch to the larger workload payload (`scripts/bench.py:92-100,153-161`). Reservation bounds payload bytes, not process RSS or kernel buffers.

## Sink and scenarios

The sink verifies the header and body checksum, then takes a single shared service mutex. At service entry it waits out any remaining outage interval; it then reevaluates elapsed time and chooses either normal rate or the slow multiplier for the whole batch. Its simulated processing time is `1000 * bytes / bytes-per-sec * multiplier` milliseconds. It sends ACK only after that processing completes, and stopping interrupts the sleep (`src/sink.cpp:10-30,39-53`; `include/prento/timing.hpp:6-15`). ACK is simulated processing, not durable storage.

The benchmark names four scenarios (`scripts/bench.py:87-102,166,174-176`):

| Scenario | Runner behavior |
| --- | --- |
| `steady` | No burst, slow interval or outage interval. |
| `burst` | Producer uses burst factor 3 for the 30%–50% offset interval. |
| `slow` | Sink multiplier 10 during an interval beginning at 30% of duration and lasting 30% of duration. |
| `outage` | Sink pauses until the end of an interval beginning at 30% of duration and lasting 30% of duration. |

Sink intervals are measured from sink startup, not producer's intended start; readiness and the producer's default start delay contribute an offset. The intervals are checked at batch service entry, not applied retroactively to work already processing (`src/sink.cpp:18-20,44-50`; `scripts/bench.py:105-117`).

## Recorded time points, outcomes and drain

`now_ns` uses C++ `steady_clock`, not a wall-clock or portable epoch (`include/prento/app.hpp:9-13`). The producer CSV is `id,producer,class,bytes,intended_ns,send_ns,end_ns,latency_ms,producer_wait_ms,status`. `intended_ns` is the planned generation time; `send_ns` is sampled after payload preparation and connection setup, immediately before sending the header; `end_ns` is sampled when recording the terminal outcome after ACK or failure. A drop has `send_ns=0` and reported producer wait 0. Latency is `(end-intended)/1e6`; producer wait is `(send-intended)/1e6` for a sent batch (`src/producer.cpp:39-50,64-80,95-106`).

The existing C++ CSV does **not** record actual creation, enqueue, dequeue, receiver arrival or sink-completion timestamps separately. Its pre-send interval therefore combines scheduled-generation lateness, queue waiting, preparation and connection setup; the post-send interval combines transfer, collector admission/service, sink processing and ACK. These sub-stages cannot be reconstructed from existing CSV data (`scripts/report.py:20-24,227-230`).

Every generated ID should have exactly one terminal outcome: `completed`, `producer_drop`, or `failed_unknown`; the latter may have reached the sink. After generation stops normally, queues are marked done and workers continue until empty, then join and flush the CSV. On a stop signal, queued work is still dequeued; a worker that observes the stop flag at its per-item check records that item as failed/unknown. An item already past that check can still complete or fail through its normal I/O path. The benchmark waits for producer exit with a duration-plus-drain deadline, saves collector metrics, and then stops services; deadline failure preserves partial results (`src/producer.cpp:53-66,78-83,88-95,111-118`; `scripts/bench.py:117-139`).

Reported metrics use completed rows for latency; throughput during the offered window uses bytes from ACKs by intended start plus duration, and drain extends from the end of that window to the last terminal record (`scripts/report.py:35-75`). These timestamps and outcomes must not be interpreted as durable ingestion or exactly-once delivery.
