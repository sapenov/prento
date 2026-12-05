# Prento wire protocol (C++ reference)

This document describes the current implementation, not a proposed extension. References are to the repository source. The protocol is used on both producer-to-collector and collector-to-sink TCP connections; it has no negotiation, authentication, transport encryption, or resynchronization mechanism. The endpoints use IPv4 TCP and set `TCP_NODELAY` ([`net.hpp:50`](../include/prento/net.hpp#L50), [`net.hpp:61`](../include/prento/net.hpp#L61), [`net.hpp:68`](../include/prento/net.hpp#L68)).

## Header and payload

Every header is exactly 32 bytes, with unsigned multibyte integers encoded most-significant byte first (network byte order). The encoder and decoder explicitly shift bytes; they do not transmit the C++ struct representation ([`net.hpp:89`](../include/prento/net.hpp#L89), [`net.hpp:97`](../include/prento/net.hpp#L97), [`net.hpp:106`](../include/prento/net.hpp#L106)).

| Offset | Bytes | Field | Meaning |
|---:|---:|---|---|
| 0 | 4 | magic | `0x46414e31` (ASCII `FAN1`) |
| 4 | 1 | version | `1` |
| 5 | 1 | type | 1 Announce, 2 Grant, 3 Ack, 4 Reject |
| 6 | 1 | critical | Boolean, exactly 0 or 1 |
| 7 | 1 | credit | Boolean, exactly 0 or 1 |
| 8 | 8 | id | Logical message ID |
| 16 | 4 | bytes | Payload length |
| 20 | 4 | hash | Payload checksum |
| 24 | 8 | intended_ns | Producer's intended schedule time in nanoseconds from its steady clock |

An Announce header describes the immediately following `bytes` payload bytes, subject to the credit exchange below; control headers have no accompanying payload. The producer generates a payload of `bytes` copies of the byte `id % 251` ([`producer.cpp:64`](../src/producer.cpp#L64)). The decoder validates magic, version, both Boolean values and the type range, but does not itself validate length, ID, checksum or timestamp ([`net.hpp:106`](../include/prento/net.hpp#L106)).

The checksum is 32-bit FNV-1a over **payload bytes only**, starting at `2166136261`, XORing each unsigned byte and multiplying by `16777619` modulo 2^32 ([`core.hpp:54`](../include/prento/core.hpp#L54)). The known vector `abc` is `440920331` ([`core_test.cpp:33`](../tests/core_test.cpp#L33)). Neither headers nor control messages are checksummed. `intended_ns` uses the producer's monotonic clock epoch, not a portable wall-clock timestamp; it is transmitted unchanged and should not be compared to a different host's clock ([`app.hpp:10`](../include/prento/app.hpp#L10), [`producer.cpp:86`](../src/producer.cpp#L86)).

## Exchanges

One producer worker uses a persistent connection and has at most one message in flight on it. In push mode it sends Announce then payload and waits for Ack. In credit mode it sends Announce, waits for Grant matching type, ID and byte count, sends payload, then waits for Ack matching type and ID ([`producer.cpp:53`](../src/producer.cpp#L53), [`producer.cpp:69`](../src/producer.cpp#L69)). A Grant is a per-message permission after collector reservation, not a cumulative byte counter. Replies reuse the request header with its type changed; there is no separate credit-release message ([`collector.cpp:108`](../src/collector.cpp#L108)).

The collector validates that the request is Announce, length is nonzero and at most its configured maximum, and the credit bit agrees with its configured admission mode. It reserves the announced length before granting or reading payload. After reading and verifying the entire payload it forwards an Announce with `credit=0` and the unchanged payload to the sink, waits for a matching sink Ack, then releases its reservation and returns Ack on success or Reject otherwise ([`collector.cpp:108`](../src/collector.cpp#L108)). The collector serializes sink service over one reusable backend connection ([`collector.cpp:120`](../src/collector.cpp#L120)).

The sink accepts only non-credit Announce frames with a nonzero length within its maximum, reads and checksums the body, simulates service, and responds with Ack using the same header fields after service completes ([`sink.cpp:39`](../src/sink.cpp#L39)). Thus an Ack represents sink completion as modeled by this experiment, not a durable-storage guarantee.

## Errors and lifecycle

The I/O loop transfers exactly the requested byte count and handles short reads/writes and transient interrupts. Each header, payload or send operation has its own deadline; EOF, socket failure or expiration raises an error ([`net.hpp:30`](../include/prento/net.hpp#L30)). These are per-operation deadlines, not one deadline for an entire exchange. Connection setup resolves the host synchronously before the timed connect polling, so that timeout does not itself bound name resolution ([`net.hpp:68`](../include/prento/net.hpp#L68)). An idle server session can wait indefinitely while running; after readability, `next_header` calls the deadline-bounded full-header read ([`net.hpp:114`](../include/prento/net.hpp#L114)).

Malformed headers fail decoding and close the session without a protocol Reject. A decodable but semantically invalid announcement, a reservation timeout, or a failure after reservation results in a best-effort Reject and session termination. Checksum mismatch, incomplete body, service timeout or backend failure leads to unsuccessful completion; failure while writing Reject can instead close the connection silently ([`collector.cpp:108`](../src/collector.cpp#L108)). An invalid sink frame or checksum, failed read or shutdown closes the sink session without a Reject ([`sink.cpp:39`](../src/sink.cpp#L39)). The collector discards a failed backend connection and attempts a fresh connection for a later message; it does not retry the failed message ([`collector.cpp:123`](../src/collector.cpp#L123)).

The producer closes its connection after any exception, classifies that message `failed_unknown`, and reconnects for later queued messages; it does not retry the failed message. A missing or invalid Ack is not proof of non-delivery ([`producer.cpp:69`](../src/producer.cpp#L69)). On normal end of generation, workers drain their queues before joining ([`producer.cpp:88`](../src/producer.cpp#L88), [`producer.cpp:111`](../src/producer.cpp#L111)). On SIGINT/SIGTERM the shared stop flag is set; collector closes its gate and shuts down client sockets, sink shuts down peer sockets, and both join sessions ([`main.cpp:44`](../src/main.cpp#L44), [`collector.cpp:140`](../src/collector.cpp#L140), [`sink.cpp:58`](../src/sink.cpp#L58)). A producer worker that observes stopping at its per-item check classifies that item as failed; an item already past that check can still complete or fail through the I/O path ([`producer.cpp:59`](../src/producer.cpp#L59)).
