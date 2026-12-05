package collector

import (
	"context"
	"io"
	"net"
	"testing"
	"testing/synctest"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func mustPanic(t *testing.T, f func()) {
	t.Helper()
	defer func() {
		if recover() == nil {
			t.Error("expected reservation misuse to panic")
		}
	}()
	f()
}

func TestCoreReservationMisuseLeavesAccountingIntact(t *testing.T) {
	g := NewGate(100, false, 2)
	item := Item{Ticket: 1, Bytes: 70}
	if !g.Acquire(context.Background(), item) {
		t.Fatal("reservation failed")
	}
	before := g.Snapshot()
	mustPanic(t, func() { g.Finish(Item{Ticket: 1, Bytes: 71}, false, false) })
	if got := g.Snapshot(); got != before {
		t.Fatalf("mismatched release changed accounting: %+v; want %+v", got, before)
	}
	g.Finish(item, true, false)
	after := g.Snapshot()
	mustPanic(t, func() { g.Finish(item, false, false) })
	if got := g.Snapshot(); got != after {
		t.Fatalf("double release changed accounting: %+v; want %+v", got, after)
	}
	if after.Reserved != 0 || after.Peak != 70 || after.Completed != 1 || after.Failed != 0 {
		t.Fatalf("unexpected final metrics: %+v", after)
	}
	other := Item{Ticket: 2, Bytes: 100}
	if !g.Acquire(context.Background(), other) {
		t.Fatal("capacity unavailable after correct release")
	}
	g.Finish(other, true, false)
}

func TestCoreZeroAndOversizeDoNotReserve(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		g := NewGate(100, false, 2)
		if g.Acquire(context.Background(), Item{Ticket: 1}) {
			t.Fatal("zero-size request admitted")
		}
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		result := make(chan bool, 1)
		go func() { result <- g.Acquire(ctx, Item{Ticket: 2, Bytes: 101}) }()
		synctest.Wait()
		if got := g.Snapshot(); got.Reserved != 0 || got.Peak != 0 || got.Admitted != 0 || got.Waiting != 1 {
			t.Fatalf("oversize waiting: %+v", got)
		}
		time.Sleep(time.Second)
		if <-result {
			t.Fatal("oversize request admitted")
		}
		if got := g.Snapshot(); got.Reserved != 0 || got.Peak != 0 || got.Admitted != 0 || got.AdmittedBytes != 0 || got.Waiting != 0 {
			t.Fatalf("after timeout: %+v", got)
		}
	})
}

func TestCorePriorityQuotaTwoSaturatesAndResets(t *testing.T) {
	s := selector{priority: true, quota: 2}
	items := []Item{{Ticket: 1, Bytes: 1}, {Ticket: 2, Bytes: 1, Critical: true}}
	for i := 0; i < 2; i++ {
		if got := s.choose(items, 2); got != 1 {
			t.Fatalf("critical opportunity %d: got index %d", i, got)
		}
		s.served(true)
	}
	// A third critical can be served when bulk does not fit; it must not
	// overflow or consume the pending bulk opportunity.
	if got := s.choose(items[1:], 1); got != 0 {
		t.Fatalf("critical-only choice %d", got)
	}
	s.served(true)
	if got := s.choose(items, 2); got != 0 {
		t.Fatalf("quota did not offer bulk: %d", got)
	}
	s.served(false)
	if got := s.choose(items, 2); got != 1 {
		t.Fatalf("bulk did not reset streak: %d", got)
	}
}

func TestCoreCompletedSessionsReleaseClientCapacity(t *testing.T) {
	front, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	health, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		front.Close()
		t.Fatal(err)
	}
	cfg := Config{Bind: "127.0.0.1", Port: front.Addr().(*net.TCPAddr).Port, MetricsPort: health.Addr().(*net.TCPAddr).Port,
		Sink: "127.0.0.1:1", Admission: "push", Policy: "fifo", BufferBytes: 64, MaxBatchBytes: 64,
		Timeout: time.Second, MaxClients: 1, PriorityQuota: 2}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() { done <- serve(ctx, cfg, front, health) }()
	t.Cleanup(func() {
		cancel()
		defer front.Close()
		defer health.Close()
		select {
		case err := <-done:
			if err != nil {
				t.Errorf("collector: %v", err)
			}
		case <-time.After(3 * time.Second):
			t.Error("collector shutdown timed out")
		}
	})
	// Each invalid announcement closes its session. With only one permitted
	// client, the next request can be served only after the prior session exits.
	for i := 0; i < 100; i++ {
		c, err := net.DialTimeout("tcp4", front.Addr().String(), time.Second)
		if err != nil {
			t.Fatalf("session %d dial: %v", i, err)
		}
		_ = c.SetDeadline(time.Now().Add(2 * time.Second))
		if err := wire.WriteHeader(c, wire.Header{Type: wire.Announce, ID: uint64(i)}); err != nil {
			c.Close()
			t.Fatalf("session %d write: %v", i, err)
		}
		reply, err := wire.ReadHeader(c)
		if err != nil || reply.Type != wire.Reject {
			c.Close()
			t.Fatalf("session %d reject: %+v %v", i, reply, err)
		}
		var b [1]byte
		_, err = c.Read(b[:])
		c.Close()
		if err != io.EOF {
			t.Fatalf("session %d did not close: %v", i, err)
		}
	}
}
