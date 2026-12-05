"""Compare actual producer ledgers and payloads over TCP across languages.

Set PRENTO_CPP_BINARY and PRENTO_GO_BINARY to executable paths. No expected
workload is synthesized here: the C++ producer is the oracle. This test is a
short correctness check, not a performance comparison.
"""
import csv
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import tempfile
import threading
import unittest


HEADER = struct.Struct("!IBBBBQIIQ")
CPP = os.environ.get("PRENTO_CPP_BINARY")
GO = os.environ.get("PRENTO_GO_BINARY")


def read_exact(sock, size):
    result = bytearray()
    while len(result) < size:
        block = sock.recv(size - len(result))
        if not block:
            raise EOFError("partial frame")
        result.extend(block)
    return bytes(result)


def fnv1a(payload):
    value = 2166136261
    for byte in payload:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


class Peer:
    """Single collector-like peer validates each batch and returns ACK."""
    def __init__(self, admission):
        self.admission = admission
        self.credit_gates = 0
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.settimeout(.1)
        self.address = self.listener.getsockname()
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.events = []
        self.errors = []
        self.workers = []
        self.thread = threading.Thread(target=self.accept)
        self.thread.start()

    def accept(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self.session, args=(conn,))
            self.workers.append(worker)
            worker.start()

    def session(self, conn):
        with conn:
            conn.settimeout(5)
            checked_credit = False
            try:
                while True:
                    first = conn.recv(1)
                    if not first:
                        return
                    header = first + read_exact(conn, HEADER.size - 1)
                    magic, version, kind, critical, credit, identity, size, digest, intended = HEADER.unpack(header)
                    if magic != 0x46414e31 or version != 1 or kind != 1 or critical > 1 or credit > 1 or not size:
                        raise AssertionError("invalid producer announcement")
                    if bool(credit) != (self.admission == "credit"):
                        raise AssertionError("announcement does not match requested admission mode")
                    if credit:
                        if not checked_credit:
                            # Keep the grant withheld and verify this connection has not
                            # sent payload during the observation window.
                            ready, _, _ = select.select([conn], [], [], .05)
                            if ready:
                                raise AssertionError("credit payload arrived before grant")
                            checked_credit = True
                            with self.lock:
                                self.credit_gates += 1
                        grant = bytearray(header)
                        grant[5] = 2
                        conn.sendall(grant)
                    body = read_exact(conn, size)
                    if fnv1a(body) != digest or body != bytes([identity % 251]) * size:
                        raise AssertionError("invalid checksum or payload bytes")
                    with self.lock:
                        self.events.append((identity, critical, size, intended))
                    ack = bytearray(header)
                    ack[5] = 3
                    conn.sendall(ack)
            except Exception as error:
                with self.lock:
                    self.errors.append(repr(error))

    def close(self):
        self.stop.set()
        self.listener.close()
        self.thread.join(timeout=2)
        for worker in self.workers:
            worker.join(timeout=6)
        if self.thread.is_alive() or any(worker.is_alive() for worker in self.workers):
            raise AssertionError("test peer failed to stop")
        if self.errors:
            raise AssertionError(f"test peer failures: {self.errors}")


def run_producer(binary, seed, admission, fraction, burst, duration_ms, rate):
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp) / "outcomes.csv"
        peer = Peer(admission)
        command = [binary, "producer", "--target", f"{peer.address[0]}:{peer.address[1]}",
                   "--admission", admission, "--duration-ms", str(duration_ms), "--start-delay-ms", "0",
                   "--rate", str(rate), "--producers", "4", "--queue-items", "128",
                   "--critical-bytes", "8", "--bulk-bytes", "128", "--timeout-ms", "2000",
                   "--critical-fraction", str(fraction), "--burst-factor", str(burst),
                   "--seed", str(seed), "--output", str(output)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
        finally:
            peer.close()
        if result.returncode:
            raise AssertionError(f"producer failed: {command}\nstdout={result.stdout}\nstderr={result.stderr}")
        with output.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        if not rows or any(row["status"] != "completed" for row in rows):
            raise AssertionError(f"producer did not complete all batches: {rows}")
        ids = [int(row["id"]) for row in rows]
        if len(ids) != len(set(ids)):
            raise AssertionError("duplicate outcome IDs")
        received = {event[0]: event for event in peer.events}
        if len(received) != len(peer.events) or set(received) != set(ids):
            raise AssertionError("wire IDs and ledger IDs differ")
        if admission == "credit" and peer.credit_gates == 0:
            raise AssertionError("no credit exchange was checked for early payload")
        origin = min(int(row["intended_ns"]) for row in rows)
        trace = []
        for row in rows:
            identity = int(row["id"])
            event = received[identity]
            expected = (identity, int(row["class"] == "critical"), int(row["bytes"]), int(row["intended_ns"]))
            if event != expected:
                raise AssertionError(f"wire event {event} differs from ledger {expected}")
            trace.append((identity, int(row["producer"]), row["class"], int(row["bytes"]), int(row["intended_ns"]) - origin))
        return sorted(trace)


class PeerProtocolTest(unittest.TestCase):
    def test_rejects_wrong_admission_flag(self):
        peer = Peer("credit")
        with socket.create_connection(peer.address) as conn:
            body = b"a"
            conn.sendall(HEADER.pack(0x46414e31, 1, 1, 0, 0, 1, 1, fnv1a(body), 0) + body)
            conn.settimeout(2)
            try:
                conn.recv(HEADER.size)
            except (ConnectionResetError, BrokenPipeError):
                pass
        with self.assertRaisesRegex(AssertionError, "admission mode"):
            peer.close()

    def test_rejects_credit_body_before_grant(self):
        peer = Peer("credit")
        with socket.create_connection(peer.address) as conn:
            body = b"a"
            conn.sendall(HEADER.pack(0x46414e31, 1, 1, 0, 1, 1, 1, fnv1a(body), 0) + body)
            conn.settimeout(2)
            try:
                conn.recv(HEADER.size)
            except (ConnectionResetError, BrokenPipeError):
                pass
        with self.assertRaisesRegex(AssertionError, "before grant"):
            peer.close()


@unittest.skipUnless(CPP and GO, "set PRENTO_CPP_BINARY and PRENTO_GO_BINARY")
class WorkloadParity(unittest.TestCase):
    def test_actual_producers_match(self):
        for seed, mode, fraction, burst, duration_ms, rate in (
            (7, "push", .31, 1, 300, 151.75), (42, "credit", .31, 3, 300, 151.75),
            (2026, "push", 0, 3, 300, 151.75), (18446744073709551615, "credit", 1, 3, 300, 151.75),
            # Exercise the MT19937-64 state transition after its first 312 words.
            (42, "push", .31, 3, 700, 600),
        ):
            with self.subTest(seed=seed, mode=mode, fraction=fraction, burst=burst, rate=rate):
                cpp = run_producer(CPP, seed, mode, fraction, burst, duration_ms, rate)
                go = run_producer(GO, seed, mode, fraction, burst, duration_ms, rate)
                self.assertEqual(cpp, go)


if __name__ == "__main__":
    if not CPP or not GO:
        raise SystemExit("Set PRENTO_CPP_BINARY and PRENTO_GO_BINARY to the producer executables")
    unittest.main()
