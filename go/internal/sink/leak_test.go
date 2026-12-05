package sink

import (
	"bytes"
	"context"
	"net"
	"runtime/pprof"
	"strings"
	"testing"
	"time"

	"github.com/sapenov/prento/go/internal/wire"
)

func TestSinkOwnedGoroutinesExit(t *testing.T) {
	ln, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	cfg := config()
	cfg.BytesPerSec = .1 // A one-byte batch occupies service until cancelled.
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	service := make(chan struct{}, 1)
	done := make(chan error, 1)
	go func() { done <- serveWithService(ctx, ln, cfg, service) }()
	active, err := net.Dial("tcp4", ln.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer active.Close()
	idle, err := net.Dial("tcp4", ln.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer idle.Close()
	body := []byte("a")
	send(t, active, wire.Header{Type: wire.Announce, ID: 1, Bytes: 1, Hash: wire.Checksum(body)}, body)
	waitForService(t, service)
	cancel()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("sink: %v", err)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("sink-owned sessions did not exit")
	}
	for _, c := range []net.Conn{active, idle} {
		_ = c.SetReadDeadline(time.Now().Add(time.Second))
		if _, err := wire.ReadHeader(c); err == nil {
			t.Fatal("unexpected acknowledgement")
		} else if ne, ok := err.(net.Error); ok && ne.Timeout() {
			t.Fatalf("connection still open: %v", err)
		}
	}
	// The profile complements the explicit serve completion and connection checks;
	// reachable blocked goroutines are not guaranteed to appear in the profile.
	p := pprof.Lookup("goroutineleak")
	if p == nil {
		t.Fatal("goroutineleak profile unavailable")
	}
	var out bytes.Buffer
	if err := p.WriteTo(&out, 1); err != nil {
		t.Fatal(err)
	}
	for _, frame := range []string{"sink.handle", "sink.serveWithService"} {
		if strings.Contains(out.String(), frame) {
			t.Fatalf("stranded sink goroutine: %s", out.String())
		}
	}
}
