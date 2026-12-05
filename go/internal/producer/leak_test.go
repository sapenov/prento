package producer

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net"
	"runtime/pprof"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func TestProducerOwnedGoroutinesExit(t *testing.T) {
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	received := make(chan struct{})
	release := make(chan struct{})
	peerDone := make(chan error, 1)
	var releaseOnce sync.Once
	unblock := func() { releaseOnce.Do(func() { close(release) }) }
	defer unblock()
	go func() {
		c, e := listener.Accept()
		if e != nil {
			peerDone <- e
			return
		}
		defer c.Close()
		_ = c.SetDeadline(time.Now().Add(5 * time.Second))
		h, e := wire.ReadHeader(c)
		if e != nil {
			peerDone <- e
			return
		}
		if _, e = io.CopyN(io.Discard, c, int64(h.Bytes)); e != nil {
			peerDone <- e
			return
		}
		close(received)
		<-release
		h.Type = wire.Ack
		if e = wire.WriteHeader(c, h); e != nil {
			peerDone <- e
			return
		}
		_, e = io.Copy(io.Discard, c)
		peerDone <- e
	}()
	cfg := baseConfig(t)
	cfg.Target = listener.Addr().String()
	cfg.DurationMS = 10000
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	var summary bytes.Buffer
	done := make(chan error, 1)
	go func() { done <- Run(ctx, cfg, &summary) }()
	select {
	case <-received:
	case <-time.After(2 * time.Second):
		t.Fatal("producer did not start exchange")
	}
	cancel()
	unblock()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("producer: %v", err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("producer workers did not exit")
	}
	select {
	case err := <-peerDone:
		if err != nil {
			t.Fatalf("test peer: %v", err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("producer did not close peer connection")
	}
	var result struct{ Generated, Completed uint64 }
	if err := json.Unmarshal(summary.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if result.Generated < 1 || result.Completed != 1 {
		t.Fatalf("in-flight batch did not complete: %s", summary.String())
	}
	// The profile only finds provably unreachable waits. Run's completion and
	// the closed peer are explicit checks for still-reachable worker state.
	p := pprof.Lookup("goroutineleak")
	if p == nil {
		t.Fatal("goroutineleak profile unavailable")
	}
	var out bytes.Buffer
	if err := p.WriteTo(&out, 1); err != nil {
		t.Fatal(err)
	}
	for _, frame := range []string{"producer.worker", "producer.Run.func"} {
		if strings.Contains(out.String(), frame) {
			t.Fatalf("stranded producer goroutine: %s", out.String())
		}
	}
}
